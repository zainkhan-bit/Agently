"""Answers a message with the agent's own version.

Two short transactions around one model call. The first stores the person's message and a running
record, the second stores the answer and the result. In between nothing is locked and no database
connection is held, so everything is checked again afterwards.

Messages, instructions and answers are private: never logged and never part of an error.
"""

import contextvars
import logging
import queue
import threading
import time
import uuid
from collections.abc import Iterator
from dataclasses import dataclass, field
from datetime import timedelta

from sqlalchemy import exists, func, select, update
from sqlalchemy.orm import Session, aliased

from app.core import clock
from app.core.config import get_settings
from app.core.database import limit_write_time
from app.core.errors import AppError, BusyError, ConflictError
from app.modules.agents.models import AgentVersion
from app.modules.agents.service import ensure_can_run, lock_agent
from app.modules.conversations.models import ASSISTANT, USER, Conversation, StoredMessage
from app.modules.conversations.service import (
    MessageInvalidError,
    MessageLimitError,
    check_message,
    lock_conversation,
    store_message,
    store_sources,
)
from app.modules.knowledge.models import READY, KnowledgeSource
from app.modules.knowledge.retrieval import Excerpt, get_retriever
from app.modules.memory import service as memory
from app.modules.providers.contract import (
    KNOWN_ERRORS,
    Completion,
    Message,
    Provider,
    ProviderError,
    ProviderNotConfiguredError,
    ProviderTimeoutError,
    Role,
    TextPiece,
    ToolCall,
)
from app.modules.providers.selection import current_disclosure, current_model
from app.modules.runtime.citations import MarkerFilter, check
from app.modules.runtime.models import (
    CANCELLED,
    FAILED,
    RUNNING,
    SUCCEEDED,
    TIMED_OUT,
    WAITING,
    Execution,
)
from app.modules.runtime.prompt import Knowledge, build_prompt, tool_result
from app.modules.tools import models as records
from app.modules.tools import validation
from app.modules.tools.models import ToolCallRecord
from app.modules.tools.registry import ToolContext, ToolSpec, get_registry
from app.modules.tools.runner import run_tool
from app.modules.usage import service as usage
from app.modules.usage.models import APPROVAL_CONTINUE, CHAT, TOOL_FOLLOWUP
from app.modules.workspaces.service import WorkspaceContext

logger = logging.getLogger(__name__)

ABANDONED_AFTER = timedelta(seconds=60)  # on top of the provider's timeout
# How often a running answer looks whether it was stopped: a proxy may keep its connection open
# after the person left, so closing the connection is not enough.
STOP_CHECK_SECONDS = 1.0
# How long a stop waits for the answer to end, so that a retry right after is not refused.
STOP_WAIT_SECONDS = 5.0
# How long a cancelled call may take to end beyond its own timeout before its run lets go of it.
CALL_END_GRACE_SECONDS = 5.0
# A call holds one of the server's 40 worker threads, which every request needs. Its slot is
# given back only once the model call itself has ended.
_slots = threading.BoundedSemaphore(8)
# Recorded for a sensitive call whose proposal could not work: it was answered, never asked.
PROPOSAL_REFUSED = "proposal_refused"
# More tool calls than this in one reply is not a model asking for tools: it is broken output.
MAX_CALLS_PER_REPLY = 10
# Why a tool call gave no result, by the status its record gets.
_STATUS_OF_CODE = {
    validation.TIMEOUT: records.TIMED_OUT,
    validation.FAILED: records.FAILED,
    validation.OUTPUT_TOO_LARGE: records.FAILED,
}


class AnswerInProgressError(ConflictError):
    code = "answer_in_progress"
    message = "The agent is still answering in this conversation. Wait for it to finish."


class AnswerWaitingApprovalError(ConflictError):
    code = "answer_waiting_approval"
    message = "The agent is waiting for you to approve or deny a request. Decide on it first."


class RequestReusedError(ConflictError):
    code = "request_reused"
    message = "This request was already used for a different message."


class RetryOutdatedError(ConflictError):
    code = "retry_outdated"
    message = "The conversation has moved on. Send the message again as a new one."


class AnswerDiscardedError(ConflictError):
    code = "answer_discarded"
    message = "The answer took too long and was not kept. Please try again."


class AnswerStoppedError(ConflictError):
    code = "answer_stopped"
    message = "The answer was stopped. Nothing was saved."


class AnswerInvalidError(AppError):
    status_code = 502
    code = "answer_invalid"
    message = "The AI returned an answer that cannot be used. Please try again."


class AnswerNotSavedError(BusyError):
    """Not its parent: by now the message is stored and the call was made."""

    code = "answer_not_saved"
    message = "The answer could not be saved. Please try again."


@dataclass
class Run:
    """One accepted message. Must be closed, which frees its slot and settles its record."""

    db: Session
    context: WorkspaceContext
    agent_id: uuid.UUID
    conversation_id: uuid.UUID
    question: StoredMessage
    answer: StoredMessage | None = None  # set at once when it had already been answered
    execution_id: uuid.UUID | None = None
    version: int = 0
    prompt: list[Message] = field(default_factory=list, repr=False)
    # What the model was given from the agent's documents, S1 first; None without documents,
    # and then the answer is stored exactly as the model wrote it.
    excerpts: list[Excerpt] | None = field(default=None, repr=False)
    provider: Provider | None = None
    # What the version enabled (checked again on every call), what is offered to the model, and
    # how many calls this answer may still make.
    enabled: tuple[str, ...] = ()
    tools: tuple[ToolSpec, ...] = ()
    calls_left: int = 0
    # A continued answer: what was said and shown before it paused, its tokens and citations.
    before: str = field(default="", repr=False)
    before_shown: str = field(default="", repr=False)
    before_tokens: tuple[int, int] = (0, 0)
    before_sources: list[Excerpt] = field(default_factory=list, repr=False)
    # Set when the answer paused for approval instead of ending: the approvals asked for.
    waiting: list = field(default_factory=list)
    # A continued answer: a failure makes it wait again instead of ending, with what it needs.
    resumable: bool = False
    _dropped: int = 0  # citations of excerpts the model was not given
    _started: float = field(default_factory=time.monotonic)
    _settled: bool = False
    _ending: tuple[str, str] = (CANCELLED, "cancelled")  # unless something else is recorded
    _closed: bool = False
    _call: "_Call | None" = field(default=None, repr=False)
    _holds_slot: bool = True

    def pieces(self) -> Iterator[str]:
        """The answer in pieces; afterwards ``answer`` is the stored one. Closing it cancels."""
        if self.answer is not None:
            yield self.answer.content
            return
        settings = get_settings()
        maximum = settings.assistant_message_max_characters
        length = 0
        markers = MarkerFilter() if self.excerpts is not None else None
        shown: list[str] = []
        said: list[str] = []  # the model's text of every round, as stored without excerpts
        tokens: tuple[int, int] | None = None
        messages = list(self.prompt)
        offered = self.tools
        deadline = self._started + settings.provider_timeout_seconds
        reserve = settings.runtime_tool_answer_reserve_seconds
        completion: Completion | None = None
        failure: AppError | None = None
        waiting: list = []  # calls of the last reply that wait for approval
        results: list[Message] = []
        rounds = 0  # model calls made, each recorded in the usage ledger once it has ended
        unrecorded = False
        try:
            while True:  # one model call per round; tool calls make another round
                # The whole answer shares one deadline once tools are involved.
                seconds = deadline - time.monotonic() if self.tools else None
                if offered and seconds - reserve <= 0:
                    offered = ()  # only time for the final answer is left
                elif offered:
                    seconds -= reserve  # a round that may ask for tools leaves room for the answer
                if seconds is not None and seconds <= 0:
                    failure = ProviderTimeoutError()
                    break
                call = self._call = _Call(self.provider, messages, offered, seconds)
                call.start()
                unrecorded, called = True, time.monotonic()
                checked = time.monotonic()
                completion = None
                while completion is None and failure is None:
                    # Waits at most until the next stop check, also while the model sends nothing.
                    item = call.next(STOP_CHECK_SECONDS - (time.monotonic() - checked))
                    if time.monotonic() - checked >= STOP_CHECK_SECONDS:
                        checked = time.monotonic()
                        failure = self._interrupted()
                        if failure is not None:
                            break
                    if item is None:
                        continue
                    if isinstance(item, TextPiece):
                        length += len(item.text)
                        if length > maximum:
                            failure = AnswerInvalidError()
                        elif markers is None:
                            yield item.text
                        else:
                            text = markers.feed(item.text)
                            shown.append(text)
                            if text:
                                yield text
                    elif isinstance(item, Completion):
                        completion = item
                    else:
                        failure = item
                if not self._end_round():
                    failure = failure or ProviderError()
                self._usage(rounds, completion, failure, time.monotonic() - called)
                rounds, unrecorded = rounds + 1, False
                if failure is not None:
                    break
                said.append(completion.text)
                previous = tokens or (0, 0)
                tokens = (
                    previous[0] + completion.input_tokens,
                    previous[1] + completion.output_tokens,
                )
                if not completion.tool_calls:
                    break
                # Only offered tools get here: _next refuses tool calls otherwise.
                messages.append(
                    Message(Role.ASSISTANT, completion.text, tool_calls=completion.tool_calls)
                )
                try:
                    results, more, waiting = self._use_tools(completion.tool_calls, deadline)
                except AppError as error:  # stopped, or given up
                    failure = error
                    break
                if waiting:
                    break
                messages += results
                if not more:
                    offered = ()  # the last round: the model must answer in text
        finally:
            self._end_call()  # before anything is settled: until then, the call is running
            self._free_slot()
            if unrecorded:  # the reader went away during a call: it was cancelled
                self._usage(rounds, None, AnswerStoppedError(), time.monotonic() - called)
        if isinstance(failure, AnswerDiscardedError):
            self._settled = True  # given up already: there is nothing left to record
            raise failure
        if failure is not None:
            self._settle(_status_of(failure), failure.code, *(tokens or ()))
            raise failure
        rest = markers.finish() if markers is not None else ""
        if rest:
            shown.append(rest)
            yield rest
        tokens = (tokens[0] + self.before_tokens[0], tokens[1] + self.before_tokens[1])
        cited = self._cited(markers)
        if waiting:
            from app.modules.runtime import approvals  # needs this module

            # The rounds before the reply that waits: its own call is the last message.
            earlier = messages[len(self.prompt) : -1]
            approvals.pause(self, completion, waiting, results, said, shown, tokens, cited, earlier)
            return
        whole = Completion(self.before + "".join(said), *tokens)
        if markers is None:
            self._store(whole, whole.text)
            return
        self._store(whole, self.before_shown + "".join(shown), cited)

    def _usage(
        self, rounds: int, completion: Completion | None, failure, seconds: float | None = None
    ) -> None:
        """One model call of this answer, in the usage ledger."""
        if self.resumable:
            purpose = APPROVAL_CONTINUE
        else:
            purpose = CHAT if rounds == 0 else TOOL_FOLLOWUP
        caller = usage.Caller(
            workspace_id=self.context.workspace.id,
            user_id=self.context.user_id,
            agent_id=self.agent_id,
            execution_id=self.execution_id,
        )
        usage.record(self.db, caller, purpose, completion, failure, seconds)

    def _cited(self, markers: MarkerFilter | None) -> list[Excerpt] | None:
        """The excerpts cited before a pause and now, each once, or None without documents."""
        if markers is None or self.excerpts is None:
            return None
        kept, dropped = check(markers.cited, len(self.excerpts))
        self._dropped += dropped
        cited = list(self.before_sources)
        for number in kept:
            excerpt = self.excerpts[number - 1]
            if all(
                (e.source_id, e.sequence) != (excerpt.source_id, excerpt.sequence) for e in cited
            ):
                cited.append(excerpt)
        return cited

    def _use_tools(
        self, calls: tuple[ToolCall, ...], deadline: float
    ) -> tuple[list[Message], bool, list[tuple[ToolCall, validation.NeedsApproval]]]:
        """Run or refuse each call, in order, and record it. Every call gets a result. Returns
        the results, whether tools may be offered again (not after a call that gave none, nor
        once no call or no time is left), and the calls that wait for approval: when there are
        any, nothing else in this reply runs and the answer pauses. Raises when the person
        stopped or the run is gone.
        """
        tools = get_registry()
        checks = [validation.check_call(call, self.enabled, tools) for call in calls]
        if any(isinstance(check, validation.NeedsApproval) for check in checks):
            results, waiting = self._propose(calls, checks)
            if waiting:
                return results, False, waiting
            return results, False, []
        return (*self._run_all(calls, deadline), [])

    def _propose(
        self, calls: tuple[ToolCall, ...], checks: list
    ) -> tuple[list[Message], list[tuple[ToolCall, validation.NeedsApproval]]]:
        """A reply with a sensitive call: nothing in it runs. Each sensitive call either waits
        for approval or, when its proposal cannot work, gets that reason at once. The others are
        refused or skipped. Raises when stopped or gone."""
        results: list[Message] = []
        waiting: list[tuple[ToolCall, validation.NeedsApproval]] = []
        allowed = self._still_allowed()
        context = self._tool_context(time.monotonic() + 5)
        for call, verdict in zip(calls, checks, strict=True):
            started = time.monotonic()
            arguments = call.arguments if isinstance(call.arguments, str) else ""
            name = call.name if isinstance(call.name, str) and call.name in get_registry() else None
            output: str | None = None
            if self.calls_left <= 0:
                code: str | None = validation.LIMIT_REACHED
            elif not allowed:
                code = validation.FAILED
            elif isinstance(verdict, validation.Refused):
                code = verdict.code
            elif isinstance(verdict, validation.NeedsApproval):
                reason = _precheck(verdict.tool, context, verdict.arguments)
                if reason is None:
                    self.calls_left -= 1
                    waiting.append((call, verdict))
                    continue
                output, code = reason, PROPOSAL_REFUSED
            else:
                code = validation.SKIPPED  # a low-risk call in a reply that waits
            payload = (
                validation.canonical(verdict.arguments)
                if not isinstance(verdict, validation.Refused)
                else arguments
            )
            self._record(name, code, started, arguments, payload)
            results.append(tool_result(str(call.id), name, output, None if output else code))
        return results, waiting

    def _run_all(self, calls: tuple[ToolCall, ...], deadline: float) -> tuple[list[Message], bool]:
        reserve = get_settings().runtime_tool_answer_reserve_seconds
        tools = get_registry()
        results: list[Message] = []
        ended = False
        for call in calls:
            started = time.monotonic()
            arguments = call.arguments if isinstance(call.arguments, str) else ""
            payload = arguments
            name = call.name if isinstance(call.name, str) and call.name in tools else None
            outcome_code: str | None
            output: str | None = None
            if self.calls_left <= 0:
                outcome_code = validation.LIMIT_REACHED
            elif ended:
                outcome_code = validation.SKIPPED
            elif not self._still_allowed():
                outcome_code = validation.FAILED  # not known to be allowed: nothing runs
            else:
                checked = validation.check_call(call, self.enabled, tools)
                if isinstance(checked, validation.Refused):
                    outcome_code = checked.code
                elif isinstance(checked, validation.NeedsApproval):
                    outcome_code = validation.APPROVAL_REQUIRED  # never runs without approval
                else:
                    payload = validation.canonical(checked.arguments)
                    seconds = min(
                        checked.tool.timeout_seconds, deadline - time.monotonic() - reserve
                    )
                    if seconds <= 0:
                        outcome_code = validation.LIMIT_REACHED
                    else:
                        self.calls_left -= 1
                        output, outcome_code = self._run(
                            checked.tool,
                            checked.arguments,
                            seconds,
                            deadline,
                            started,
                            arguments,
                            payload,
                        )
            self._record(name, outcome_code, started, arguments, payload)
            results.append(tool_result(str(call.id), name, output, outcome_code))
            ended = ended or outcome_code is not None
        # A stop during the last tool must not start another model call.
        failure = self._interrupted()
        if failure is not None:
            raise failure
        more = not ended and self.calls_left > 0 and deadline - time.monotonic() > reserve
        return results, more

    def _still_allowed(self) -> bool:
        """Before a tool runs: the run is still going and the person is still a member (leaving
        deletes the run). Raises when stopped or gone. A failed read is a no, unlike for text."""
        try:
            row = self.db.execute(
                select(Execution.status, Execution.stop_requested_at).where(
                    Execution.id == self.execution_id
                )
            ).one_or_none()
            self.db.commit()
        except Exception as error:  # noqa: BLE001
            self.db.rollback()
            logger.warning("tool not run: run not checked (%s)", type(error).__name__)
            return False
        if row is None or row.status != RUNNING:
            raise AnswerDiscardedError()
        if row.stop_requested_at is not None:
            raise AnswerStoppedError()
        return True

    def _run(
        self,
        tool: ToolSpec,
        arguments,
        seconds: float,
        deadline: float,
        started: float,
        raw: str,
        payload: str,
    ) -> tuple[str | None, str | None]:
        context = self._tool_context(min(deadline, time.monotonic() + seconds))
        try:
            outcome = run_tool(
                tool, arguments, context, seconds, STOP_CHECK_SECONDS, self._interrupted
            )
        except AnswerStoppedError:
            self._record(tool.name, "stopped", started, raw, payload, records.CANCELLED)
            raise
        return outcome.output, outcome.code

    def _tool_context(self, deadline: float) -> ToolContext:
        """Who a tool runs for: the session's own workspace, person, agent and conversation."""
        return ToolContext(
            workspace_id=self.context.workspace.id,
            user_id=self.context.user_id,
            agent_id=self.agent_id,
            agent_version=self.version,
            conversation_id=self.conversation_id,
            cancel=threading.Event(),
            deadline=deadline,
        )

    def _record(
        self,
        name: str | None,
        code: str | None,
        started: float,
        arguments: str | None,
        payload: str,
        status: str | None = None,
    ) -> None:
        """Metadata only: the size of what the model sent and a keyed fingerprint, not the text."""
        if status is None:
            status = (
                records.SUCCEEDED if code is None else _STATUS_OF_CODE.get(code, records.REFUSED)
            )
        logger.info("tool call %s (%s, %s)", status, name or "unknown", code or "ok")
        try:
            limit_write_time(self.db)
            self.db.add(
                ToolCallRecord(
                    execution_id=self.execution_id,
                    conversation_id=self.conversation_id,
                    workspace_id=self.context.workspace.id,
                    user_id=self.context.user_id,
                    agent_id=self.agent_id,
                    agent_version=self.version,
                    tool_name=name,
                    status=status,
                    error_code=code,
                    duration_ms=int((time.monotonic() - started) * 1000),
                    argument_bytes=len((arguments or payload).encode(errors="replace")),
                    argument_fingerprint=validation.fingerprint(name or "", payload),
                    created_at=clock.now(),
                )
            )
            self.db.commit()
        except Exception as error:  # noqa: BLE001 - the answer goes on; the run is checked again
            self.db.rollback()
            logger.warning("tool call not recorded (%s)", type(error).__name__)

    def _interrupted(self) -> AppError | None:
        """Whether someone stopped this run, or gave it up. Gives the connection back at once."""
        try:
            row = self.db.execute(
                select(Execution.status, Execution.stop_requested_at).where(
                    Execution.id == self.execution_id
                )
            ).one_or_none()
            self.db.commit()
        except Exception as error:  # noqa: BLE001 - the answer goes on; storing checks again
            self.db.rollback()
            logger.warning("stop not checked (%s)", type(error).__name__)
            return None
        if row is None or row.status != RUNNING:
            return AnswerDiscardedError()
        return AnswerStoppedError() if row.stop_requested_at is not None else None

    def _end_call(self) -> None:
        """Cancel the model call and wait for it to end, then give its slot back: before the
        record is settled, so that one conversation never holds two. A call that will not end
        keeps the slot, and gives it back itself when it does.
        """
        call, self._call = self._call, None
        if call is None:
            return
        seconds = get_settings().provider_timeout_seconds + CALL_END_GRACE_SECONDS
        if call.end(seconds):
            self._free_slot()
        else:
            self._holds_slot = False
            logger.warning("model call outlived its run")

    def _end_round(self) -> bool:
        """End one model call but keep the slot for the next round. False when the call will
        not end: it then keeps the slot itself, and this answer cannot go on."""
        call, self._call = self._call, None
        if call is None:
            return True
        if call.end(get_settings().provider_timeout_seconds + CALL_END_GRACE_SECONDS):
            return True
        self._holds_slot = False
        logger.warning("model call outlived its run")
        return False

    def _free_slot(self) -> None:
        if self._holds_slot:
            self._holds_slot = False
            _slots.release()

    def _store(self, completion: Completion, text: str, cited: list[Excerpt] | None = None) -> None:
        self._ending = (FAILED, "internal_error")
        failure: AppError | None = None
        tokens = (completion.input_tokens, completion.output_tokens)
        try:
            self._store_answer(completion, text, cited)
        except MessageInvalidError:
            failure = AnswerInvalidError()
        except BusyError:
            failure = AnswerNotSavedError()
        except AppError as error:
            failure = error
        if failure is not None:
            self._settle(_status_of(failure), failure.code, *tokens)
            raise failure

    def _store_answer(self, completion: Completion, text: str, cited: list[Excerpt] | None) -> None:
        """``text`` is what the person saw; ``cited`` the excerpts its markers named."""
        # 404 if the conversation, the agent or the membership is gone by now.
        lock_conversation(self.db, self.context, self.agent_id, self.conversation_id)
        execution = self.db.scalar(
            select(Execution)
            .where(Execution.id == self.execution_id)
            .with_for_update()
            .execution_options(populate_existing=True)
        )
        if execution is None or execution.status != RUNNING:
            raise AnswerDiscardedError()
        if execution.stop_requested_at is not None:
            raise AnswerStoppedError()
        answer = store_message(
            self.db,
            self.context,
            self.agent_id,
            self.conversation_id,
            role=ASSISTANT,
            content=text,
            agent_version=self.version,
        )
        if cited is not None:
            execution.citations_dropped = self._dropped
            store_sources(self.db, answer, cited)
        execution.status = SUCCEEDED
        execution.paused = None  # private, and no longer needed
        execution.answer_sequence = answer.sequence
        execution.input_tokens = completion.input_tokens
        execution.output_tokens = completion.output_tokens
        execution.finished_at = clock.now()
        execution.duration_ms = self._duration()
        self.db.commit()
        self._settled = True
        self.answer = answer

    def _settle(
        self,
        status: str,
        code: str,
        input_tokens: int | None = None,
        output_tokens: int | None = None,
    ) -> None:
        """Record how it ended. If that fails, the record is abandoned later."""
        self._settled = True
        if code == AnswerStoppedError.code:
            code = "stopped"
        if self.resumable:
            self._wait_again(code)
            return
        logger.warning("answer not stored (%s)", code)
        try:
            self.db.rollback()
            limit_write_time(self.db)
            self.db.execute(
                update(Execution)
                .where(Execution.id == self.execution_id, Execution.status == RUNNING)
                .values(
                    status=status,
                    error_code=code,
                    input_tokens=input_tokens,
                    output_tokens=output_tokens,
                    finished_at=clock.now(),
                    duration_ms=self._duration(),
                )
                .execution_options(synchronize_session=False)
            )
            self.db.commit()
        except Exception as error:  # noqa: BLE001 - the person gets the first error
            self.db.rollback()
            logger.warning("execution not settled (%s)", type(error).__name__)

    def _wait_again(self, code: str) -> None:
        """A continued answer that failed waits again, with what it needs and the results of
        approved calls already kept, so that continuing never runs a call twice."""
        logger.warning("continued answer not stored (%s), waiting again", code)
        try:
            self.db.rollback()
            limit_write_time(self.db)
            self.db.execute(
                update(Execution)
                .where(Execution.id == self.execution_id, Execution.status == RUNNING)
                .values(status=WAITING, stop_requested_at=None)
                .execution_options(synchronize_session=False)
            )
            self.db.commit()
        except Exception as error:  # noqa: BLE001 - the person gets the first error
            self.db.rollback()
            logger.warning("continued answer not put back (%s)", type(error).__name__)

    def _duration(self) -> int:
        return int((time.monotonic() - self._started) * 1000)

    def close(self) -> None:
        """Frees the slot and settles the record, also when the pieces were never asked for."""
        if self._closed:
            return
        self._closed = True
        try:
            self._end_call()
            if self.execution_id is not None and not self._settled:
                self._settle(*self._ending)
        finally:
            self._free_slot()


class _Call:
    """The model call, on its own thread, so that waiting for the model can be cut short.

    Hands over items, errors included, and ends with the first that is not a piece.
    """

    def __init__(
        self,
        provider: Provider | None,
        prompt: list[Message],
        tools: tuple[ToolSpec, ...] = (),
        seconds: float | None = None,  # the provider's timeout when None
    ) -> None:
        self._provider = provider
        self._prompt = list(prompt)
        self._tools = tools
        self._seconds = seconds
        self._cancel = threading.Event()
        self._items: queue.SimpleQueue = queue.SimpleQueue()
        self._ended = threading.Event()
        self._lock = threading.Lock()
        self._owns_slot = False
        self._thread = threading.Thread(
            # The request's context: its log lines keep the request id.
            target=contextvars.copy_context().run,
            args=(self._run,),
            name="answer",
            daemon=True,
        )

    def start(self) -> None:
        self._thread.start()

    def next(self, seconds: float) -> TextPiece | Completion | ProviderError | None:
        """The next item, or None when there was none within ``seconds``."""
        try:
            return self._items.get(timeout=max(seconds, 0.001))
        except queue.Empty:
            return None

    def end(self, seconds: float) -> bool:
        """Cancel and wait. False if it is still running: it then gives the slot back itself."""
        self._cancel.set()
        self._ended.wait(seconds)
        with self._lock:
            if not self._ended.is_set():
                self._owns_slot = True
            return not self._owns_slot

    def _run(self) -> None:
        stream = None
        try:
            stream = _start(self._provider, self._prompt, self._cancel, self._tools, self._seconds)
            while not self._cancel.is_set():
                item = _next(stream, bool(self._tools))
                self._items.put(item)
                if not isinstance(item, TextPiece):
                    break
        finally:
            _close(stream)
            with self._lock:
                self._ended.set()
                owns_slot = self._owns_slot
            if owns_slot:
                _slots.release()


def stop(
    db: Session,
    context: WorkspaceContext,
    agent_id: uuid.UUID,
    conversation_id: uuid.UUID,
    request_id: uuid.UUID,
) -> None:
    """Stop the answer to this request, if one is being made. Nothing of it will be stored.

    Only asks: the run cancels its call and records the end itself, so the conversation stays
    busy until the call has really ended. Waits a little for that, so a retry is not refused.
    """
    lock_conversation(db, context, agent_id, conversation_id)
    question = _question(db, conversation_id, request_id)
    stopping = None
    if question is not None:
        stopping = db.scalar(
            update(Execution)
            .where(
                Execution.conversation_id == conversation_id,
                Execution.message_sequence == question.sequence,
                Execution.status == RUNNING,
            )
            .values(stop_requested_at=func.coalesce(Execution.stop_requested_at, clock.now()))
            .returning(Execution.id)
            .execution_options(synchronize_session=False)
        )
    db.commit()
    if stopping is not None:
        _wait_for_end(db, stopping)


def _wait_for_end(db: Session, execution_id: uuid.UUID) -> None:
    deadline = time.monotonic() + STOP_WAIT_SECONDS
    while True:
        status = db.scalar(select(Execution.status).where(Execution.id == execution_id))
        db.commit()
        if status != RUNNING or time.monotonic() >= deadline:
            return
        time.sleep(0.05)


def find_answer(
    db: Session, conversation: Conversation, *, request_id: uuid.UUID, content: str
) -> tuple[StoredMessage, StoredMessage] | None:
    """What a repeated request was already answered with. Needs no call, so nothing refuses it."""
    question = _question(db, conversation.id, request_id)
    if question is None:
        return None
    if question.content != content:
        raise RequestReusedError()
    answer = _answer_to(db, question)
    return (question, answer) if answer is not None else None


def accept(
    db: Session,
    context: WorkspaceContext,
    agent_id: uuid.UUID,
    conversation_id: uuid.UUID,
    provider: Provider | None,
    *,
    request_id: uuid.UUID,
    content: str,
) -> Run:
    """Check everything that can be checked and store the message. Commits. Close the result."""
    if provider is None:
        raise ProviderNotConfiguredError()
    check_message(USER, content, None)
    if not _slots.acquire(blocking=False):
        logger.warning("message refused (no free slot)")
        raise ProviderError()
    try:
        return _accept(db, context, agent_id, conversation_id, provider, request_id, content)
    except BaseException:
        _slots.release()
        raise


def _accept(
    db: Session,
    context: WorkspaceContext,
    agent_id: uuid.UUID,
    conversation_id: uuid.UUID,
    provider: Provider,
    request_id: uuid.UUID,
    content: str,
) -> Run:
    agent = lock_agent(db, context, agent_id)
    conversation = lock_conversation(db, context, agent_id, conversation_id)
    question = _question(db, conversation_id, request_id)
    if question is not None and question.content != content:
        raise RequestReusedError()
    if question is not None:
        answer = _answer_to(db, question)
        if answer is not None:
            db.commit()
            return Run(db, context, agent_id, conversation_id, question, answer)
    ensure_can_run(agent)
    _ensure_not_running(db, conversation)
    if question is not None and question.sequence != conversation.message_count:
        raise RetryOutdatedError()
    settings = get_settings()
    needed = 1 if question is not None else 2  # the answer must have room too
    if conversation.message_count + needed > settings.message_limit_per_conversation:
        raise MessageLimitError()
    version = db.scalars(
        select(AgentVersion).where(
            AgentVersion.agent_id == agent.id, AgentVersion.number == agent.current_version
        )
    ).one()
    end = question.sequence if question is not None else conversation.message_count + 1
    knowledge = _knowledge(db, context, agent.id, version, content)
    tools, calls_left = _tools_on_offer(db, conversation_id, version)
    prompt = build_prompt(
        version,
        _history(db, conversation, end, settings.runtime_history_messages),
        content,
        token_budget=settings.runtime_input_token_budget,
        knowledge=knowledge,
        # Read with the agent locked, as memory writes are: a note deleted or switched off
        # before this message was accepted is not sent.
        notes=memory.notes_for_prompt(db, context, agent.id),
        tools=tools,
        tool_calls=calls_left,
    )
    if question is None:
        question = store_message(
            db,
            context,
            agent_id,
            conversation_id,
            role=USER,
            content=content,
            request_id=request_id,
        )
    execution = Execution(
        id=uuid.uuid4(),
        conversation_id=conversation_id,
        agent_id=agent_id,
        agent_version=version.number,
        message_sequence=question.sequence,
        status=RUNNING,
        model=current_model(),
        disclosure=current_disclosure(),
        started_at=clock.now(),
    )
    db.add(execution)
    # Also gives the connection back: the call can take long.
    db.commit()
    return Run(
        db,
        context,
        agent_id,
        conversation_id,
        question,
        execution_id=execution.id,
        version=version.number,
        prompt=prompt.messages,
        excerpts=prompt.excerpts if knowledge is not None else None,
        provider=provider,
        enabled=tuple(version.tools),
        tools=tools,
        calls_left=calls_left,
    )


def _tools_on_offer(
    db: Session, conversation_id: uuid.UUID, version: AgentVersion
) -> tuple[tuple[ToolSpec, ...], int]:
    """The enabled tools that still exist, and how many calls this answer may make: the
    per-answer cap, or what the conversation has left of its hourly cap. Sensitive ones are
    offered too: each call waits for the person's approval."""
    registry = get_registry()
    tools = tuple(registry[name] for name in version.tools if name in registry)
    if not tools:
        return (), 0
    settings = get_settings()
    used = db.scalar(
        select(func.count())
        .select_from(ToolCallRecord)
        .where(
            ToolCallRecord.conversation_id == conversation_id,
            ToolCallRecord.created_at > clock.now() - timedelta(hours=1),
        )
    )
    left = min(settings.tool_calls_per_turn, settings.tool_calls_per_conversation_per_hour - used)
    return (tools, left) if left > 0 else ((), 0)


def _knowledge(
    db: Session,
    context: WorkspaceContext,
    agent_id: uuid.UUID,
    version: AgentVersion,
    content: str,
) -> Knowledge | None:
    """The best excerpts for this message, or None when the agent has no ready document.

    Searches with the start of the message only, as long as a search question may be.
    """
    has_documents = db.scalar(
        select(
            exists().where(
                KnowledgeSource.workspace_id == context.workspace.id,
                KnowledgeSource.agent_id == agent_id,
                KnowledgeSource.status == READY,
            )
        )
    )
    if not has_documents:
        return None
    settings = get_settings()
    excerpts = get_retriever().search(
        db,
        context.workspace.id,
        agent_id,
        content[: settings.knowledge_search_question_max_chars],
        settings.runtime_excerpts_per_turn,
    )
    return Knowledge(excerpts, general_answers=version.general_answers)


def _question(
    db: Session, conversation_id: uuid.UUID, request_id: uuid.UUID
) -> StoredMessage | None:
    return db.scalar(
        select(StoredMessage).where(
            StoredMessage.conversation_id == conversation_id,
            StoredMessage.request_id == request_id,
        )
    )


def _answer_to(db: Session, question: StoredMessage) -> StoredMessage | None:
    return db.scalar(
        select(StoredMessage)
        .join(
            Execution,
            (Execution.conversation_id == StoredMessage.conversation_id)
            & (Execution.answer_sequence == StoredMessage.sequence),
        )
        .where(
            StoredMessage.conversation_id == question.conversation_id,
            Execution.message_sequence == question.sequence,
            Execution.status == SUCCEEDED,
        )
    )


def _ensure_not_running(db: Session, conversation: Conversation) -> None:
    """The conversation must be locked. A run that its server never finished is given up. An
    answer that waits for approval holds the conversation until it goes on."""
    waiting = db.scalar(
        select(
            exists().where(
                Execution.conversation_id == conversation.id, Execution.status == WAITING
            )
        )
    )
    if waiting:
        raise AnswerWaitingApprovalError()
    running = db.scalar(
        select(Execution)
        .where(Execution.conversation_id == conversation.id, Execution.status == RUNNING)
        .with_for_update()
        .execution_options(populate_existing=True)
    )
    if running is None:
        return
    timeout = timedelta(seconds=get_settings().provider_timeout_seconds) + ABANDONED_AFTER
    now = clock.now()
    if running.started_at > now - timeout:
        raise AnswerInProgressError()
    if running.paused is not None:
        # A continued answer whose server never finished it waits again, as a failure would.
        running.status = WAITING
        running.stop_requested_at = None
        db.commit()  # kept, although the request is refused
        raise AnswerWaitingApprovalError()
    running.status = FAILED
    running.error_code = "abandoned"
    running.finished_at = now
    db.flush()


def _history(
    db: Session, conversation: Conversation, end: int, maximum: int
) -> list[tuple[str, str]]:
    """The newest answered exchanges before ``end``, oldest first.

    Only those sent under the notice in force now: text typed under another one must not go to
    someone the person was not told about then.
    """
    question, answer = aliased(StoredMessage), aliased(StoredMessage)
    rows = db.execute(
        select(question.content, answer.content)
        .select_from(Execution)
        .join(
            question,
            (question.conversation_id == Execution.conversation_id)
            & (question.sequence == Execution.message_sequence),
        )
        .join(
            answer,
            (answer.conversation_id == Execution.conversation_id)
            & (answer.sequence == Execution.answer_sequence),
        )
        .where(
            Execution.conversation_id == conversation.id,
            Execution.status == SUCCEEDED,
            Execution.disclosure == current_disclosure(),
            Execution.message_sequence < end,
        )
        .order_by(Execution.message_sequence.desc())
        .limit(maximum // 2)
    ).all()
    return [(first, second) for first, second in reversed(rows)]


# Errors are returned, not raised, where they happen: raised there, they would keep the adapter's
# error, which may hold private text, as their context. Only known classes survive.


def _known(error: Exception) -> ProviderError:
    return type(error)() if type(error) in KNOWN_ERRORS else ProviderError()


def _start(
    provider: Provider | None,
    prompt: list[Message],
    cancel: threading.Event,
    tools: tuple[ToolSpec, ...] = (),
    seconds: float | None = None,
):
    settings = get_settings()
    extra = {"tools": tuple(tool.definition() for tool in tools)} if tools else {}
    try:
        return provider.stream(
            prompt,
            timeout_seconds=settings.provider_timeout_seconds if seconds is None else seconds,
            max_output_tokens=settings.runtime_max_output_tokens,
            cancel=cancel,
            **extra,
        )
    except Exception:  # noqa: BLE001
        return None


def _next(stream, tools_offered: bool = False) -> TextPiece | Completion | ProviderError:
    try:
        item = next(stream)
    except StopIteration:
        return ProviderError()
    except Exception as error:  # noqa: BLE001
        return _known(error)
    if isinstance(item, TextPiece) and isinstance(item.text, str):
        return item
    if isinstance(item, Completion) and isinstance(item.text, str):
        counts = (item.input_tokens, item.output_tokens)
        calls_ok = not item.tool_calls or (tools_offered and _well_formed(item.tool_calls))
        if calls_ok and all(type(count) is int and 0 <= count < 10**9 for count in counts):
            return item
    return ProviderError()


def _well_formed(calls) -> bool:
    """Tool calls the runtime can answer: whether they may run is decided later."""
    return (
        isinstance(calls, tuple)
        and len(calls) <= MAX_CALLS_PER_REPLY
        and all(
            isinstance(call, ToolCall) and isinstance(call.id, str) and 0 < len(call.id) <= 64
            for call in calls
        )
        and len({call.id for call in calls}) == len(calls)
    )


def _close(stream) -> None:
    try:
        if stream is not None:
            stream.close()
    except Exception as error:  # noqa: BLE001
        logger.warning("model stream not closed (%s)", type(error).__name__)


def _precheck(tool: ToolSpec, context: ToolContext, arguments) -> str | None:
    """A tool's own check of a proposal. A check that fails is a no, never a crash."""
    if tool.precheck is None:
        return None
    try:
        return tool.precheck(context, arguments)
    except Exception as error:  # noqa: BLE001 - reported by type only
        logger.warning("tool %s proposal not checked (%s)", tool.name, type(error).__name__)
        return "Error: the proposal could not be checked"


def _status_of(failure: AppError) -> str:
    if isinstance(failure, AnswerStoppedError):
        return CANCELLED
    return TIMED_OUT if isinstance(failure, ProviderTimeoutError) else FAILED
