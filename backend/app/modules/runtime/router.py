"""Sending a message to an agent, under its conversation."""

import json
import uuid
from collections.abc import Iterator
from typing import Annotated, Literal

import anyio
from fastapi import APIRouter, Depends, status
from fastapi.responses import StreamingResponse
from pydantic import BaseModel, ConfigDict, Field, StrictBool
from sqlalchemy import select
from sqlalchemy.orm import Session
from starlette.concurrency import run_in_threadpool

from app.core.errors import AppError, NotFoundError, RateLimitError
from app.modules.agents.dependencies import AgentInWorkspace
from app.modules.agents.schemas import UtcDatetime
from app.modules.conversations.dependencies import OwnConversation, never_cached
from app.modules.conversations.models import StoredMessage
from app.modules.conversations.schemas import MessageOut
from app.modules.conversations.service import messages_out
from app.modules.identity import throttle
from app.modules.identity.dependencies import CurrentUser, Db
from app.modules.providers.selection import CurrentProvider, check_disclosure
from app.modules.runtime import approvals, service
from app.modules.runtime.models import WAITING, Execution
from app.modules.tools.models import ToolApproval
from app.modules.workspaces.dependencies import MemberContext

router = APIRouter(
    prefix="/workspaces/{workspace_id}/agents/{agent_id}/conversations/{conversation_id}",
    tags=["runtime"],
    dependencies=[Depends(never_cached)],
)


class MessageLimitReachedError(RateLimitError):
    message = "You or your workspace sent too many messages. Please try again later."


class SendMessage(BaseModel):
    """A person's words. The role, version, model and provider are never theirs to choose."""

    model_config = ConfigDict(extra="forbid")

    # A new random id for each message; the same one again when a request is repeated.
    request_id: uuid.UUID
    content: str = Field(repr=False)


class ApprovalOut(BaseModel):
    """A sensitive tool call. The summary is shown as plain text, and only while pending."""

    id: uuid.UUID
    tool_name: str
    status: Literal["pending", "approved", "denied", "expired"]
    summary: str | None = Field(repr=False)
    expires_at: UtcDatetime
    decided_at: UtcDatetime | None
    created_at: UtcDatetime
    message_sequence: int  # the person's message whose answer asked for it
    answer_sequence: int | None  # that answer, once stored
    waiting: bool  # that answer waits now: to decide, then continue or discard


class AnswerOut(BaseModel):
    message: MessageOut
    answer: MessageOut | None  # None while the answer waits for approval
    approvals: list[ApprovalOut] = []


class ApprovalList(BaseModel):
    items: list[ApprovalOut]
    # What the answer that waits had shown before it paused; None when nothing waits.
    waiting_text: str | None = Field(default=None, repr=False)


class Decision(BaseModel):
    model_config = ConfigDict(extra="forbid")

    approve: StrictBool


def _approval(approval: ToolApproval, execution: Execution) -> ApprovalOut:
    expired = approvals.is_expired(approval)
    return ApprovalOut(
        id=approval.id,
        tool_name=approval.tool_name,
        status="expired" if expired else approval.status,
        summary=None if expired else approval.summary,
        expires_at=approval.expires_at,
        decided_at=approval.decided_at,
        created_at=approval.created_at,
        message_sequence=execution.message_sequence,
        answer_sequence=execution.answer_sequence,
        waiting=execution.status == WAITING,
    )


def _out(db: Session, message: StoredMessage, answer: StoredMessage | None) -> AnswerOut:
    if answer is None:
        return AnswerOut(message=messages_out(db, [message])[0], answer=None)
    question, reply = messages_out(db, [message, answer])
    return AnswerOut(message=question, answer=reply)


def get_approval(
    approval_id: uuid.UUID, conversation: OwnConversation, context: MemberContext, db: Db
) -> ToolApproval:
    """404 unless it belongs to the caller's own conversation in the path.

    Every route with ``approval_id`` in its path must depend on this;
    tests/test_tenant_isolation.py enforces it.
    """
    approval = db.scalar(
        select(ToolApproval).where(
            ToolApproval.id == approval_id,
            ToolApproval.conversation_id == conversation.id,
            ToolApproval.workspace_id == context.workspace.id,
            ToolApproval.user_id == context.user_id,
        )
    )
    if approval is None:
        raise NotFoundError()
    return approval


OwnApproval = Annotated[ToolApproval, Depends(get_approval)]


def count_message(_: OwnConversation, context: MemberContext, user: CurrentUser, db: Db) -> None:
    """After the creator check, so that nobody else's requests count. Commits."""
    limits = throttle.message_limits(user.id, context.workspace.id)
    if throttle.record_attempt(db, limits) is None:
        raise MessageLimitReachedError()


@router.post(
    "/messages", status_code=status.HTTP_201_CREATED, dependencies=[Depends(count_message)]
)
def send_message(
    body: SendMessage,
    conversation: OwnConversation,
    agent: AgentInWorkspace,
    context: MemberContext,
    db: Db,
    provider: CurrentProvider,
    disclosure: str = "none",
) -> AnswerOut:
    """``disclosure`` is the notice the person saw. A message sent under another is not sent on."""
    found = service.find_answer(db, conversation, request_id=body.request_id, content=body.content)
    if found is not None:
        return _out(db, *found)
    check_disclosure(disclosure)
    run = service.accept(
        db,
        context,
        agent.id,
        conversation.id,
        provider,
        request_id=body.request_id,
        content=body.content,
    )
    try:
        for _ in run.pieces():
            pass
        out = _out(db, run.question, run.answer)
        if run.waiting:
            out.approvals = [_approval(a, _execution(db, a)) for a in run.waiting]
        return out
    finally:
        run.close()


@router.post("/messages/stream", dependencies=[Depends(count_message)])
def stream_message(
    body: SendMessage,
    conversation: OwnConversation,
    agent: AgentInWorkspace,
    context: MemberContext,
    db: Db,
    provider: CurrentProvider,
    disclosure: str = "none",
) -> StreamingResponse:
    """Like ``send_message``, as server-sent events: ``message``, then ``piece`` events with
    text, then ``done`` with both messages, or ``error``. Everything refused before the call is an
    ordinary error response. Closing the connection cancels the answer, also before it began.
    """
    found = service.find_answer(db, conversation, request_id=body.request_id, content=body.content)
    if found is not None:
        return _events(db, None, *found)
    check_disclosure(disclosure)
    run = service.accept(
        db,
        context,
        agent.id,
        conversation.id,
        provider,
        request_id=body.request_id,
        content=body.content,
    )
    return _events(db, run, run.question, None)


class StopAnswer(BaseModel):
    model_config = ConfigDict(extra="forbid")

    request_id: uuid.UUID  # of the message whose answer is to stop, and of no other


@router.post("/messages/stop", status_code=status.HTTP_204_NO_CONTENT)
def stop_answer(
    body: StopAnswer,
    conversation: OwnConversation,
    agent: AgentInWorkspace,
    context: MemberContext,
    db: Db,
) -> None:
    """Stop the answer to one message, also when its connection is still open somewhere.

    Returns once it has ended, or after a few seconds; read the messages to see what was kept.
    """
    service.stop(db, context, agent.id, conversation.id, body.request_id)


def _events(
    db: Session, run: service.Run | None, question: StoredMessage, answer: StoredMessage | None
) -> StreamingResponse:
    body = _Events(db, run, question, answer)
    headers = {
        # no-transform: a compressing proxy would hold the pieces back.
        "Cache-Control": "private, no-store, no-transform",
        "X-Accel-Buffering": "no",
    }
    return _EventResponse(body, media_type="text/event-stream", headers=headers)


class _EventResponse(StreamingResponse):
    """Closes its events however the response ends: also when the connection closed before the
    body was ever read. Then nothing else would close the run and give its slot back.
    """

    def __init__(self, events: "_Events", **kwargs) -> None:
        super().__init__(events, **kwargs)
        self._events = events

    async def __call__(self, scope, receive, send) -> None:
        try:
            await super().__call__(scope, receive, send)
        finally:
            # By now no thread is reading the events: a cancelled read is waited for.
            with anyio.CancelScope(shield=True):
                await run_in_threadpool(self._events.close)


class _Events:
    """The events of one answer. Closing it closes the run, whether reading began or not."""

    def __init__(
        self,
        db: Session,
        run: service.Run | None,
        question: StoredMessage,
        answer: StoredMessage | None,
    ) -> None:
        self._db = db
        self._run = run
        self._events = self._make(question, answer)

    def __iter__(self) -> "_Events":
        return self

    def __next__(self) -> str:
        return next(self._events)

    def close(self) -> None:
        try:
            self._events.close()
        finally:
            if self._run is not None:
                self._run.close()

    def _make(self, question: StoredMessage, answer: StoredMessage | None) -> Iterator[str]:
        run = self._run
        yield _event("message", _message(question))
        if run is None:
            yield _event("done", _out(self._db, question, answer).model_dump(mode="json"))
            return
        failure: AppError | None = None
        try:
            for piece in run.pieces():
                yield _event("piece", {"text": piece})
        except AppError as error:  # fixed texts only, so they may be shown
            failure = error
        finally:
            run.close()  # before the last event: by then, a retry must find the run ended
        if failure is not None:
            yield _event("error", {"code": failure.code, "message": failure.message})
        elif run.waiting:
            asked = [_approval(a, _execution(self._db, a)) for a in run.waiting]
            yield _event(
                "approval",
                {
                    "message": _message(run.question),
                    "approvals": [item.model_dump(mode="json") for item in asked],
                },
            )
        else:
            yield _event("done", _out(self._db, run.question, run.answer).model_dump(mode="json"))


def _execution(db: Session, approval: ToolApproval) -> Execution:
    return db.get(Execution, approval.execution_id)


@router.get("/approvals")
def list_approvals(conversation: OwnConversation, context: MemberContext, db: Db) -> ApprovalList:
    """This conversation's sensitive tool calls, oldest first: pending ones to decide, and the
    outcome of decided ones."""
    rows = approvals.list_approvals(db, context, conversation.id)
    waiting = next((e for _, e in rows if e.status == WAITING and e.paused is not None), None)
    text = None
    if waiting is not None:
        shown = waiting.paused.get("shown")
        text = shown if shown is not None else waiting.paused.get("text")
    return ApprovalList(
        items=[_approval(approval, execution) for approval, execution in rows],
        waiting_text=text,
    )


@router.post("/approvals/discard", status_code=status.HTTP_204_NO_CONTENT)
def discard_answer(
    conversation: OwnConversation, agent: AgentInWorkspace, context: MemberContext, db: Db
) -> None:
    """Give up the answer that waits: nothing more runs, and the conversation takes messages
    again."""
    approvals.discard(db, context, agent.id, conversation.id)


@router.post("/approvals/{approval_id}/decision")
def decide(
    body: Decision,
    approval: OwnApproval,
    conversation: OwnConversation,
    agent: AgentInWorkspace,
    context: MemberContext,
    db: Db,
) -> ApprovalOut:
    """Approve or deny one request, once, before it expires. Only the conversation's owner can.
    Continue the answer once none of its requests is pending."""
    decided = approvals.decide(db, context, agent.id, conversation.id, approval.id, body.approve)
    return _approval(decided, _execution(db, decided))


@router.post("/approvals/continue")
def continue_answer(
    conversation: OwnConversation,
    agent: AgentInWorkspace,
    context: MemberContext,
    db: Db,
    provider: CurrentProvider,
    disclosure: str = "none",
) -> StreamingResponse:
    """Go on with the answer that waited, as ``messages/stream`` does: approved calls run, the
    others are refused, and the model answers once more with no tools."""
    check_disclosure(disclosure)
    run = approvals.resume(db, context, agent.id, conversation.id, provider)
    return _events(db, run, run.question, None)


def _message(message: StoredMessage) -> dict:
    return MessageOut.model_validate(message, from_attributes=True).model_dump(mode="json")


def _event(name: str, data: dict) -> str:
    return f"event: {name}\ndata: {json.dumps(data, ensure_ascii=False)}\n\n"
