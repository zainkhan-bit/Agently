"""Import every model module so ``Base.metadata`` is complete (used by Alembic and tests)."""

from app.core.database import Base
from app.modules.agents.models import Agent, AgentVersion
from app.modules.conversations.models import Conversation, MessageSource, StoredMessage
from app.modules.identity.models import AuthThrottleEvent, User, UserSession
from app.modules.jobs.models import Job
from app.modules.knowledge.models import KnowledgeChunk, KnowledgeFile, KnowledgeSource
from app.modules.memory.models import MemoryNote, MemorySetting
from app.modules.operations.models import WorkerHeartbeat
from app.modules.providers.tables import ProviderSpend
from app.modules.runtime.models import Execution
from app.modules.tools.models import ToolApproval, ToolCallRecord
from app.modules.usage.models import UsageRecord
from app.modules.workspaces.models import Membership, Workspace

__all__ = [
    "Agent",
    "AgentVersion",
    "AuthThrottleEvent",
    "Base",
    "Conversation",
    "Execution",
    "Job",
    "KnowledgeChunk",
    "KnowledgeFile",
    "KnowledgeSource",
    "Membership",
    "MemoryNote",
    "MemorySetting",
    "MessageSource",
    "ProviderSpend",
    "StoredMessage",
    "ToolApproval",
    "ToolCallRecord",
    "User",
    "UsageRecord",
    "UserSession",
    "WorkerHeartbeat",
    "Workspace",
]
