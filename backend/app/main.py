"""FastAPI application factory."""

import logging

from fastapi import FastAPI

from app.core.config import get_settings
from app.core.errors import register_error_handlers
from app.core.logs import configure_logging
from app.core.metrics import MetricsMiddleware
from app.core.origin_guard import OriginGuardMiddleware
from app.core.request_id import RequestIdMiddleware
from app.core.security_headers import SecurityHeadersMiddleware
from app.modules import health
from app.modules.activity import router as activity
from app.modules.agent_builder import router as agent_builder
from app.modules.agents import router as agents
from app.modules.conversations import router as conversations
from app.modules.identity import router as identity
from app.modules.knowledge import router as knowledge
from app.modules.memory import router as memory
from app.modules.operations import router as operations
from app.modules.runtime import router as runtime
from app.modules.tools import router as tools
from app.modules.tools.registry import check_registry, get_registry
from app.modules.usage import router as usage
from app.modules.workspaces import router as workspaces


def create_app() -> FastAPI:
    settings = get_settings()
    settings.check_production_safety()
    if settings.model_provider == "gemini":
        settings.check_gemini()
    check_registry(get_registry())
    configure_logging(settings.log_level, settings.log_format)
    if (
        settings.is_production
        and settings.model_provider == "gemini"
        and settings.gemini_tier == "free"
    ):
        # Allowed only by ALLOW_FREE_GEMINI_IN_PRODUCTION (check_gemini). Google may use and review
        # what the free tier receives; every notice says so. Not for real customers.
        logging.getLogger(__name__).warning(
            "Gemini free tier in production: Google may use prompts and responses to improve its"
            " products and people may review them; switch to GEMINI_TIER=paid before customers"
        )
    if (
        settings.is_production
        and not settings.trusted_proxy_hops
        and not settings.proxy_shared_secret
    ):
        # Allowed (a backend reached directly), but behind a proxy every visitor would share one
        # throttling bucket: say so where the operator looks.
        logging.getLogger(__name__).warning(
            "client addresses come from the socket only: set PROXY_SHARED_SECRET or "
            "TRUSTED_PROXY_HOPS behind a proxy (docs/DEPLOY.md)"
        )
    app = FastAPI(
        title=f"{settings.brand_name} API",
        # Interactive docs only outside production.
        docs_url=None if settings.is_production else "/api/docs",
        redoc_url=None,
        # Bodies are read before any throttle runs. Upload routes will need their own limit.
        max_body_size=64 * 1024,
        openapi_url=None if settings.is_production else "/api/openapi.json",
    )
    # Last added is outermost: rejected requests still get a request ID.
    app.add_middleware(OriginGuardMiddleware, allowed_origins=settings.allowed_origins)
    app.add_middleware(RequestIdMiddleware)
    app.add_middleware(SecurityHeadersMiddleware)
    app.add_middleware(MetricsMiddleware)  # outermost: counts refusals and crashes too
    register_error_handlers(app)
    app.include_router(health.router, prefix="/api")
    app.include_router(identity.router, prefix="/api")
    app.include_router(workspaces.router, prefix="/api")
    app.include_router(agents.router, prefix="/api")
    app.include_router(conversations.router, prefix="/api")
    app.include_router(knowledge.router, prefix="/api")
    app.include_router(knowledge.search_router, prefix="/api")
    app.include_router(runtime.router, prefix="/api")
    app.include_router(memory.router, prefix="/api")
    app.include_router(tools.router, prefix="/api")
    app.include_router(agent_builder.router, prefix="/api")
    app.include_router(usage.router, prefix="/api")
    app.include_router(activity.router, prefix="/api")
    app.include_router(operations.router, prefix="/api")
    return app


app = create_app()
