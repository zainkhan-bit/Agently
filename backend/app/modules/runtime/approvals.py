"""Approvals: a sensitive tool call waits for the person who owns the conversation.

An answer that asks for a sensitive tool pauses: the execution waits (``waiting_approval``) with
what it needs to go on, and each such call gets a ``tool_approvals`` row. The person approves or
denies each one, once, within ``TOOL_APPROVAL_MINUTES``. When none is pending, the person
continues the answer: approved calls run with exactly the arguments that were approved (checked
against the fingerprint), denied or expired ones get a structured refusal, and the model is called
once more with no tools. Its text completes the same stored answer.

Arguments and summaries are private. They are kept only while an approval is pending and while
the answer waits, and are never logged.
"""

import logging
import time
import uuid
from datetime import timedelta

from sqlalchemy import select, update
from sqlalchemy.orm import Session

from app.core import clock
from app.core.config import get_settings
from app.core.errors import AppError, ConflictError, NotFoundError
from app.modules.agents.models import AgentVersion
from app.modules.agents.service import ensure_can_run, lock_agent
from app.modules.conversations.models import StoredMessage
from app.modules.conversations.service import lock_conversation
from app.modules.knowledge.retrieval import Excerpt
from app.modules.memory import service as memory
from app.modules.providers.contract import (
    Completion,
    Message,
    Provider,
    ProviderError,
    ProviderNotConfiguredError,
    Role,
    ToolCall,
)
from app.modules.runtime import service
from app.modules.runtime.models import RUNNING, WAITING, Execution
from app.modules.runtime.prompt import build_prompt, tool_result
from app.modules.tools import models as records
from app.modules.tools import validation
from app.modules.tools.models import APPROVED, DENIED, EXPIRED, PENDING, ToolApproval
from app.modules.tools.registry import get_registry
from app.modules.tools.runner import run_tool
from app.modules.workspaces.service import WorkspaceContext

logger = logging.getLogger(__name__)


class NothingWaitingError(ConflictError):
    code = "nothing_waiting"
    message = "No answer in this conversation is waiting for approval."


class ApprovalsPendingError(ConflictError):
    code = "approvals_pending"
    message = "Approve or deny every request of this answer first."


class ApprovalDecidedError(ConflictError):
    code = "approval_decided"
    message = "This request was already approved or denied."


class ApprovalExpiredError(ConflictError):
    code = "approval_expired"
    message = "This request has expired. Continue the answer to let the agent know."


def pause(
    run: "service.Run",
    reply: Completion,
    waiting: list,
    results: list[Message],
    said: list[str],
    shown: list[str],
    tokens: tuple[int, int],
    cited: list[Excerpt] | None,
    earlier: list[Message] | None = None,
) -> None:
    """Keep what the answer needs to go on and ask for each sensitive call. Commits.

    ``earlier`` holds the rounds of this answer before the reply that waits: the tool calls the
    model made and their results, so that the continued answer is given them again."""
    db = run.db
    now = clock.now()
    minutes = get_settings().tool_approval_minutes
    paused = {
        "text": run.before + "".join(said),
        "reply": reply.text,
        "earlier": [_message(message) for message in earlier or []],
        "shown": run.before_shown + "".join(shown) if run.excerpts is not None else None,
        "sources": [_excerpt(excerpt) for excerpt in cited] if cited is not None else None,
        "dropped": run._dropped,
        "tokens": list(tokens),
        "calls": [
            {
                "id": call.id,
                "name": call.name if isinstance(call.name, str) else "",
                "arguments": call.arguments if isinstance(call.arguments, str) else "",
                "signature": call.signature,
            }
            for call in reply.tool_calls
        ],
        "results": {message.tool_call_id: message.content for message in results},
    }
    try:
        lock_conversation(db, run.context, run.agent_id, run.conversation_id)
        execution = db.scalar(
            select(Execution)
            .where(Execution.id == run.execution_id)
            .with_for_update()
            .execution_options(populate_existing=True)
        )
        if execution is None or execution.status != RUNNING:
            raise service.AnswerDiscardedError()
        if execution.stop_requested_at is not None:
            raise service.AnswerStoppedError()
        execution.status = WAITING
        execution.paused = paused
        asked = []
        for call, check in waiting:
            canonical = validation.canonical(check.arguments)
            approval = ToolApproval(
                id=uuid.uuid4(),
                execution_id=execution.id,
                conversation_id=run.conversation_id,
                workspace_id=run.context.workspace.id,
                user_id=run.context.user_id,
                agent_id=run.agent_id,
                agent_version=run.version,
                call_id=call.id,
                tool_name=check.tool.name,
                status=PENDING,
                arguments=check.arguments.model_dump(mode="json"),
                summary=check.tool.summary(check.arguments),
                argument_fingerprint=validation.fingerprint(check.tool.name, canonical),
                expires_at=now + timedelta(minutes=minutes),
                created_at=now,
            )
            db.add(approval)
            asked.append(approval)
        db.commit()
    except service.AnswerDiscardedError:
        db.rollback()
        run._settled = True
        raise
    except AppError as error:
        run._settle(service._status_of(error), error.code, *tokens)
        raise
    except Exception as error:  # noqa: BLE001 - recorded by type only
        logger.warning("answer not paused (%s)", type(error).__name__)
        failure = service.AnswerNotSavedError()
        run._settle(service.FAILED, failure.code, *tokens)
        raise failure from None
    run._settled = True
    run.waiting = asked
    logger.info("answer waits for %d approval(s)", len(asked))


def list_approvals(
    db: Session, context: WorkspaceContext, conversation_id: uuid.UUID
) -> list[tuple[ToolApproval, Execution]]:
    """The conversation's approvals, newest answer last. Pending ones past their time read as
    expired; they are recorded so when decided or continued."""
    rows = db.execute(
        select(ToolApproval, Execution)
        .join(Execution, Execution.id == ToolApproval.execution_id)
        .where(
            ToolApproval.conversation_id == conversation_id,
            ToolApproval.workspace_id == context.workspace.id,
            ToolApproval.user_id == context.user_id,
        )
        .order_by(ToolApproval.created_at, ToolApproval.call_id)
        .limit(200)
    ).all()
    return [(approval, execution) for approval, execution in rows]


def is_expired(approval: ToolApproval) -> bool:
    return approval.status == EXPIRED or (
        approval.status == PENDING and approval.expires_at <= clock.now()
    )


def decide(
    db: Session,
    context: WorkspaceContext,
    agent_id: uuid.UUID,
    conversation_id: uuid.UUID,
    approval_id: uuid.UUID,
    approve: bool,
) -> ToolApproval:
    """Approve or deny one request, once, in time. Commits."""
    lock_conversation(db, context, agent_id, conversation_id)
    approval = db.scalar(
        select(ToolApproval)
        .where(
            ToolApproval.id == approval_id,
            ToolApproval.conversation_id == conversation_id,
            ToolApproval.user_id == context.user_id,
        )
        .with_for_update()
        # Read again under the lock: the request may hold an older copy, from before another
        # decision was committed.
        .execution_options(populate_existing=True)
    )
    if approval is None:
        raise NotFoundError()
    if approval.status != PENDING:
        db.commit()
        raise ApprovalExpiredError() if approval.status == EXPIRED else ApprovalDecidedError()
    if approval.expires_at <= clock.now():
        _expire(approval)
        db.commit()
        raise ApprovalExpiredError()
    approval.status = APPROVED if approve else DENIED
    approval.decided_at = clock.now()
    approval.arguments = None  # the answer keeps the call it will run, checked by fingerprint
    approval.summary = None
    db.commit()
    logger.info("tool approval %s", approval.status)
    return approval


def _expire(approval: ToolApproval) -> None:
    approval.status = EXPIRED
    approval.arguments = None
    approval.summary = None


def resume(
    db: Session,
    context: WorkspaceContext,
    agent_id: uuid.UUID,
    conversation_id: uuid.UUID,
    provider: Provider | None,
) -> "service.Run":
    """Go on with the answer that waits, once nothing is pending. Commits. Close the result."""
    if provider is None:
        raise ProviderNotConfiguredError()
    if not service._slots.acquire(blocking=False):
        logger.warning("continue refused (no free slot)")
        raise ProviderError()
    try:
        return _resume(db, context, agent_id, conversation_id, provider)
    except BaseException:
        service._slots.release()
        raise


def _resume(
    db: Session,
    context: WorkspaceContext,
    agent_id: uuid.UUID,
    conversation_id: uuid.UUID,
    provider: Provider,
) -> "service.Run":
    agent = lock_agent(db, context, agent_id)
    conversation = lock_conversation(db, context, agent_id, conversation_id)
    execution = db.scalar(
        select(Execution)
        .where(Execution.conversation_id == conversation_id, Execution.status == WAITING)
        .with_for_update()
        .execution_options(populate_existing=True)
    )
    if execution is None:
        raise NothingWaitingError()
    ensure_can_run(agent)
    approvals = db.scalars(
        select(ToolApproval)
        .where(ToolApproval.execution_id == execution.id)
        .with_for_update()
        .execution_options(populate_existing=True)
    ).all()
    for approval in approvals:
        if approval.status == PENDING and approval.expires_at <= clock.now():
            _expire(approval)
    if any(approval.status == PENDING for approval in approvals):
        db.commit()
        raise ApprovalsPendingError()
    paused = dict(execution.paused)
    decisions = {approval.call_id: approval for approval in approvals}
    version = db.scalars(
        select(AgentVersion).where(
            AgentVersion.agent_id == agent.id, AgentVersion.number == execution.agent_version
        )
    ).one()
    question = db.scalars(
        select(StoredMessage).where(
            StoredMessage.conversation_id == conversation_id,
            StoredMessage.sequence == execution.message_sequence,
        )
    ).one()
    settings = get_settings()
    registry = get_registry()
    earlier = [_from_message(item) for item in paused.get("earlier", [])]
    calls_before = [call.name for message in earlier for call in message.tool_calls]
    names = [*calls_before, *(call["name"] for call in paused["calls"])]
    specs = tuple(dict.fromkeys(registry[name] for name in names if name in registry))
    # The same mode as before the pause: with documents (citations) or without.
    cited = paused["shown"] is not None
    knowledge = (
        service._knowledge(db, context, agent.id, version, question.content) if cited else None
    )
    prompt = build_prompt(
        version,
        service._history(db, conversation, question.sequence, settings.runtime_history_messages),
        question.content,
        token_budget=settings.runtime_input_token_budget,
        knowledge=knowledge,
        notes=memory.notes_for_prompt(db, context, agent.id),
        tools=specs,
        tool_calls=len(names),
    )
    # Running again, with locks given back before any tool runs: a tool may take them itself.
    # What it needs stays until the answer is stored, so that a failure can wait again.
    execution.status = RUNNING
    execution.started_at = clock.now()
    db.commit()
    run = service.Run(
        db,
        context,
        agent_id,
        conversation_id,
        question,
        execution_id=execution.id,
        version=version.number,
        prompt=prompt.messages,
        excerpts=prompt.excerpts if cited else None,
        provider=provider,
        enabled=(),
        tools=(),
        calls_left=0,
        before=paused["text"],
        before_shown=paused["shown"] if cited else "",
        before_tokens=tuple(paused["tokens"]),
        before_sources=[_from_excerpt(item) for item in paused["sources"] or []],
    )
    run._dropped = paused.get("dropped", 0)
    run.resumable = True
    try:
        calls = tuple(
            ToolCall(call["id"], call["name"], call["arguments"], call["signature"])
            for call in paused["calls"]
        )
        results = [_result(run, call, paused, decisions, version) for call in calls]
    except BaseException:
        run._holds_slot = False  # resume() gives the slot back
        run.close()
        raise
    # Rows paused before "reply" was kept hold the whole text there, as the model was given then.
    reply = Message(Role.ASSISTANT, paused.get("reply", paused["text"]), tool_calls=calls)
    run.prompt = [*run.prompt, *earlier, reply, *results]
    return run


def _result(
    run: "service.Run",
    call: ToolCall,
    paused: dict,
    decisions: dict[str, ToolApproval],
    version: AgentVersion,
) -> Message:
    """The result of one call of the paused reply: given before, or decided now."""
    earlier = paused["results"]
    if call.id in earlier:
        return Message(Role.TOOL, earlier[call.id], tool_call_id=call.id)
    approval = decisions.get(call.id)
    started = time.monotonic()
    name = approval.tool_name if approval is not None else None
    if approval is None:
        code: str | None = validation.SKIPPED
    elif approval.status == DENIED:
        code = validation.APPROVAL_DENIED
    elif approval.status == EXPIRED:
        code = validation.APPROVAL_EXPIRED
    else:
        output, code = _run_approved(run, call, approval, version)
        run._record(name, code, started, call.arguments, _payload(call), _status(code))
        result = tool_result(call.id, name, output, code)
        _keep(run, paused, call.id, result.content)  # never run again, even if the answer fails
        return result
    run._record(name, code, started, call.arguments, _payload(call), records.REFUSED)
    return tool_result(call.id, name, None, code)


def _run_approved(
    run: "service.Run", call: ToolCall, approval: ToolApproval, version: AgentVersion
) -> tuple[str | None, str | None]:
    """Exactly the approved call: the same tool, still enabled, with arguments that match the
    fingerprint the person approved."""
    tool = get_registry().get(approval.tool_name)
    if tool is None or tool.name not in version.tools or call.name != tool.name:
        return None, validation.NOT_ENABLED
    checked = validation.check_call(call, version.tools, get_registry())
    if not isinstance(checked, validation.NeedsApproval):
        return None, validation.FAILED
    canonical = validation.canonical(checked.arguments)
    if validation.fingerprint(tool.name, canonical) != approval.argument_fingerprint:
        logger.warning("approved call not run: arguments changed")
        return None, validation.FAILED
    settings = get_settings()
    deadline = run._started + settings.provider_timeout_seconds
    seconds = min(tool.timeout_seconds, deadline - time.monotonic() - 1)
    if seconds <= 0:
        return None, validation.LIMIT_REACHED
    outcome = run_tool(
        tool,
        checked.arguments,
        run._tool_context(deadline),
        seconds,
        service.STOP_CHECK_SECONDS,
        run._interrupted,
    )
    return outcome.output, outcome.code


def _keep(run: "service.Run", paused: dict, call_id: str, content: str) -> None:
    paused["results"] = {**paused["results"], call_id: content}
    run.db.execute(update(Execution).where(Execution.id == run.execution_id).values(paused=paused))
    run.db.commit()


def discard(
    db: Session, context: WorkspaceContext, agent_id: uuid.UUID, conversation_id: uuid.UUID
) -> None:
    """Give up the answer that waits: nothing more runs, its requests expire, and the
    conversation takes messages again. Commits."""
    lock_conversation(db, context, agent_id, conversation_id)
    execution = db.scalar(
        select(Execution)
        .where(Execution.conversation_id == conversation_id, Execution.status == WAITING)
        .with_for_update()
        .execution_options(populate_existing=True)
    )
    if execution is None:
        raise NothingWaitingError()
    for approval in db.scalars(
        select(ToolApproval)
        .where(ToolApproval.execution_id == execution.id, ToolApproval.status == PENDING)
        .with_for_update()
    ):
        _expire(approval)
    execution.status = service.FAILED
    execution.error_code = "discarded"
    execution.finished_at = clock.now()
    execution.paused = None
    db.commit()
    logger.info("waiting answer discarded")


def _payload(call: ToolCall) -> str:
    return call.arguments if isinstance(call.arguments, str) else ""


def _status(code: str | None) -> str:
    if code is None:
        return records.SUCCEEDED
    return service._STATUS_OF_CODE.get(code, records.REFUSED)


def _message(message: Message) -> dict:
    """An earlier round, as kept while the answer waits: private, like the rest of it."""
    return {
        "role": message.role.value,
        "content": message.content,
        "tool_call_id": message.tool_call_id,
        "calls": [
            {
                "id": call.id,
                "name": call.name,
                "arguments": call.arguments,
                "signature": call.signature,
            }
            for call in message.tool_calls
        ],
    }


def _from_message(item: dict) -> Message:
    calls = tuple(
        ToolCall(call["id"], call["name"], call["arguments"], call["signature"])
        for call in item["calls"]
    )
    return Message(
        Role(item["role"]), item["content"], tool_calls=calls, tool_call_id=item["tool_call_id"]
    )


def _excerpt(excerpt: Excerpt) -> dict:
    """What storing a citation needs. Never the excerpt's text."""
    return {
        "source_id": str(excerpt.source_id),
        "source_name": excerpt.source_name,
        "page": excerpt.page,
        "sequence": excerpt.sequence,
    }


def _from_excerpt(item: dict) -> Excerpt:
    return Excerpt(
        source_id=uuid.UUID(item["source_id"]),
        source_name=item["source_name"],
        page=item["page"],
        sequence=item["sequence"],
        text="",
    )
