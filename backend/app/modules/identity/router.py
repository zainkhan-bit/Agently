"""Authentication endpoints under /api/auth."""

from fastapi import APIRouter, Response, status

from app.modules.identity import service, sessions
from app.modules.identity.dependencies import CurrentUser, Db, Info, SessionToken
from app.modules.identity.models import User
from app.modules.identity.schemas import (
    DeleteAccountRequest,
    LoginRequest,
    PublicUser,
    RegisterRequest,
)

router = APIRouter(prefix="/auth", tags=["auth"])

# Every route that works without a session. Any other route must depend on get_current_user;
# tests/test_route_inventory.py enforces this. Logout is public so that a browser with an
# expired session can still clear its cookie.
PUBLIC_ROUTES = frozenset(
    {
        ("GET", "/api/health"),
        ("GET", "/api/health/ready"),
        # Guarded by its own bearer token (METRICS_TOKEN), and 404 without one: no session.
        ("GET", "/api/internal/metrics"),
        ("POST", "/api/auth/register"),
        ("POST", "/api/auth/login"),
        ("POST", "/api/auth/logout"),
        # Interactive docs: not registered in production.
        ("GET", "/api/docs"),
        ("GET", "/api/openapi.json"),
        ("GET", "/docs/oauth2-redirect"),
    }
)


@router.post("/register", status_code=status.HTTP_201_CREATED, response_model=PublicUser)
def register(body: RegisterRequest, response: Response, db: Db, info: Info) -> User:
    # accept_terms is checked by the schema: an account never exists without it.
    user, token = service.register(
        db, body.email, body.password.get_secret_value(), info, body.captcha_token
    )
    sessions.set_cookie(response, token)
    return user


@router.post("/login", response_model=PublicUser)
def login(body: LoginRequest, response: Response, db: Db, info: Info) -> User:
    user, token = service.login(
        db, body.email, body.password.get_secret_value(), info, body.captcha_token
    )
    sessions.set_cookie(response, token)
    return user


@router.post("/logout", status_code=status.HTTP_204_NO_CONTENT)
def logout(response: Response, db: Db, token: SessionToken, info: Info) -> None:
    service.logout(db, token, info)
    sessions.clear_cookie(response)


@router.get("/me", response_model=PublicUser)
def me(user: CurrentUser) -> User:
    return user


@router.post("/delete-account", status_code=status.HTTP_204_NO_CONTENT)
def delete_account(
    body: DeleteAccountRequest, response: Response, user: CurrentUser, db: Db, info: Info
) -> None:
    """Permanent. The session goes with the account, and its cookie is cleared."""
    service.delete_account(db, user, body.password.get_secret_value(), info)
    sessions.clear_cookie(response)
