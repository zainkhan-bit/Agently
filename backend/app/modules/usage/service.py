"""Recording model calls in the usage ledger, and reading what a workspace used.

A row is written once per call, on the caller's own session, after the call has ended. Tokens the
provider did not report stay unknown, and so does the cost. Writing it never fails the caller:
a lost row is logged by type, which is better than failing an answer that was already paid for.
"""

import logging
import uuid
from dataclasses import dataclass
from datetime import UTC, datetime

from sqlalchemy import exists, func, select
from sqlalchemy.orm import Session

from app.core import clock
from app.core.config import get_settings
from app.core.database import limit_write_time
from app.core.metrics import METRICS
from app.modules.agents.models import Agent, AgentVersion
from app.modules.identity.models import User
from app.modules.providers.contract import (
    Completion,
    ProviderBudgetError,
    ProviderTimeoutError,
)
from app.modules.providers.models import GEMINI_MODELS
from app.modules.runtime.models import Execution
from app.modules.usage.models import (
    BUILDER,
    CANCELLED,
    FAILED,
    SUCCEEDED,
    TIMED_OUT,
    UsageRecord,
)
from app.modules.workspaces.models import Membership, Workspace
from app.modules.workspaces.service import WorkspaceContext

logger = logging.getLogger(__name__)


@dataclass(frozen=True)
class Caller:
    """Who a call was made for. Never a conversation: that is private."""

    workspace_id: uuid.UUID
    user_id: uuid.UUID
    agent_id: uuid.UUID | None = None
    execution_id: uuid.UUID | None = None


def provider_and_model() -> tuple[str, str]:
    settings = get_settings()
    if settings.model_provider == "gemini":
        return "gemini", settings.gemini_model
    return settings.model_provider or "none", "mock"


def estimate(model: str, input_tokens: int, output_tokens: int) -> int:
    """Nano-dollars, from the server's price table: the spending limit settles the same way."""
    spec = GEMINI_MODELS.get(model)
    return spec.cost(input_tokens, output_tokens) if spec is not None else 0


def status_of(completion: Completion | None, failure: Exception | None) -> str:
    if failure is None and completion is not None:
        return SUCCEEDED
    if failure is not None and getattr(failure, "code", None) == "answer_stopped":
        return CANCELLED
    return TIMED_OUT if isinstance(failure, ProviderTimeoutError) else FAILED


def record(
    db: Session,
    caller: Caller,
    purpose: str,
    completion: Completion | None,
    failure: Exception | None = None,
    seconds: float | None = None,
) -> None:
    """One call. Commits. A link whose row was deleted meanwhile is left out. A call the
    spending limit refused was never sent, and is not a call."""
    if isinstance(failure, ProviderBudgetError):
        return
    status = status_of(completion, failure)
    if seconds is not None:
        METRICS.model_call(purpose, seconds, status not in (SUCCEEDED, CANCELLED))
    provider, model = provider_and_model()
    known = completion is not None and all(
        type(count) is int and count >= 0
        for count in (completion.input_tokens, completion.output_tokens)
    )
    values = {
        "workspace_ref": caller.workspace_id,
        "user_ref": caller.user_id,
        "purpose": purpose,
        "provider": provider,
        "model": model,
        "status": status,
        "input_tokens": completion.input_tokens if known else None,
        "output_tokens": completion.output_tokens if known else None,
        "cost_nano_usd": (
            estimate(model, completion.input_tokens, completion.output_tokens) if known else None
        ),
        "created_at": clock.now(),
    }
    links = {
        "workspace_id": caller.workspace_id,
        "user_id": caller.user_id,
        "agent_id": caller.agent_id,
        "execution_id": caller.execution_id,
        "spend_id": completion.spend_id if completion is not None else None,
    }
    links = _present(db, links)
    for attempt in (links, {"spend_id": links["spend_id"]}):
        try:
            limit_write_time(db)
            db.add(UsageRecord(id=uuid.uuid4(), **values, **attempt))
            db.commit()
            return
        except Exception as error:  # noqa: BLE001 - never fails the caller
            db.rollback()
            logger.warning("usage not recorded (%s)", type(error).__name__)


_LINKED = {"workspace_id": Workspace, "user_id": User, "agent_id": Agent, "execution_id": Execution}


def _present(db: Session, links: dict) -> dict:
    """The links whose rows still exist, in one query: a deleted agent or execution never drops
    the workspace or the person. The links are also checked at commit (they are deferred), so a
    row deleted after this check makes the commit fail, and the row is written again with only
    its spending link."""
    asked = [name for name, table in _LINKED.items() if links[name] is not None]
    if not asked:
        return links
    try:
        found = db.execute(
            select(*(exists().where(_LINKED[name].id == links[name]).label(name) for name in asked))
        ).one()
        db.commit()
    except Exception as error:  # noqa: BLE001 - the insert tries with the links anyway
        db.rollback()
        logger.warning("usage links not checked (%s)", type(error).__name__)
        return links
    return {**links, **{name: None for name in asked if not getattr(found, name)}}


@dataclass
class Totals:
    calls: int = 0
    input_tokens: int = 0
    output_tokens: int = 0
    cost_nano_usd: int = 0
    unknown_calls: int = 0  # the provider did not report tokens: not counted above

    def add(self, row) -> None:
        self.calls += row.calls
        self.input_tokens += row.input_tokens or 0
        self.output_tokens += row.output_tokens or 0
        self.cost_nano_usd += row.cost_nano_usd or 0
        self.unknown_calls += row.unknown_calls


@dataclass
class Summary:
    month: str
    scope: str  # "workspace" for owners, "own" for members
    totals: Totals
    # (kind, agent id, name, totals): kind is "agent", "builder" or "deleted".
    by_agent: list[tuple[str, uuid.UUID | None, str | None, Totals]]
    # (user id, email, totals); None for owners' view only. Former members are one group.
    by_member: list[tuple[uuid.UUID | None, str | None, Totals]] | None


def month_bounds(month: str | None) -> tuple[str, datetime, datetime]:
    """A UTC calendar month, "YYYY-MM", the current one by default."""
    now = clock.now().astimezone(UTC)
    if month is None:
        year, number = now.year, now.month
    else:
        year, number = int(month[:4]), int(month[5:7])
    start = datetime(year, number, 1, tzinfo=UTC)
    end = datetime(year + (number == 12), number % 12 + 1, 1, tzinfo=UTC)
    return f"{year:04d}-{number:02d}", start, end


def summarize(db: Session, context: WorkspaceContext, month: str | None) -> Summary:
    """Owners see the workspace, by agent and by member; members see only their own use."""
    label, start, end = month_bounds(month)
    owner = context.role == "owner"
    where = [
        # The copy, not the link: a workspace id is never reused, and membership was checked.
        UsageRecord.workspace_ref == context.workspace.id,
        UsageRecord.created_at >= start,
        UsageRecord.created_at < end,
    ]
    if not owner:
        where.append(UsageRecord.user_ref == context.user_id)
    measures = (
        func.count().label("calls"),
        func.sum(UsageRecord.input_tokens).label("input_tokens"),
        func.sum(UsageRecord.output_tokens).label("output_tokens"),
        func.sum(UsageRecord.cost_nano_usd).label("cost_nano_usd"),
        func.count().filter(UsageRecord.input_tokens.is_(None)).label("unknown_calls"),
    )
    totals = Totals()
    by_agent: dict[tuple[str, uuid.UUID | None], Totals] = {}
    names: dict[uuid.UUID, str] = {}
    agent_rows = db.execute(
        select(UsageRecord.agent_id, UsageRecord.purpose, *measures)
        .where(*where)
        .group_by(UsageRecord.agent_id, UsageRecord.purpose)
    ).all()
    ids = {row[0] for row in agent_rows if row[0] is not None}
    if ids:
        names = dict(
            db.execute(
                select(Agent.id, AgentVersion.name)
                .join(
                    AgentVersion,
                    (AgentVersion.agent_id == Agent.id)
                    & (AgentVersion.number == Agent.current_version),
                )
                .where(Agent.id.in_(ids), Agent.workspace_id == context.workspace.id)
            ).all()
        )
    for row in agent_rows:
        agent_id, built = row[0], row[1] == BUILDER
        if agent_id is not None and agent_id in names:
            key = ("agent", agent_id)
        else:
            key = ("builder", None) if built else ("deleted", None)
        by_agent.setdefault(key, Totals()).add(row)
        totals.add(row)
    agents = [
        (kind, agent_id, names.get(agent_id) if agent_id else None, value)
        for (kind, agent_id), value in by_agent.items()
    ]
    agents.sort(key=lambda item: (-item[3].cost_nano_usd, -item[3].calls, item[2] or ""))
    members = None
    if owner:
        emails = dict(
            db.execute(
                select(User.id, User.email)
                .join(Membership, Membership.user_id == User.id)
                .where(Membership.workspace_id == context.workspace.id)
            ).all()
        )
        grouped: dict[uuid.UUID | None, Totals] = {}
        for row in db.execute(
            select(UsageRecord.user_ref, *measures).where(*where).group_by(UsageRecord.user_ref)
        ).all():
            key = row[0] if row[0] in emails else None
            grouped.setdefault(key, Totals()).add(row)
        members = [(user_id, emails.get(user_id), value) for user_id, value in grouped.items()]
        members.sort(key=lambda item: (-item[2].cost_nano_usd, -item[2].calls, item[1] or "~"))
    return Summary(label, "workspace" if owner else "own", totals, agents, members)
