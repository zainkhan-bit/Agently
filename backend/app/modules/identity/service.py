"""Registration, login and logout rules.

Throttle rows are committed before anything raises: ``get_db`` rolls back on exceptions, which
would otherwise discard the record of a failed attempt.
"""

from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.core import clock
from app.core.config import get_settings
from app.core.database import limit_write_time
from app.core.errors import (
    AuthenticationError,
    ConflictError,
    PermissionDeniedError,
    RateLimitError,
)
from app.modules.identity import events, passwords, sessions, throttle
from app.modules.identity.events import RequestInfo
from app.modules.identity.models import User
from app.modules.knowledge import storage as knowledge_storage
from app.modules.workspaces import service as workspaces


class InvalidCredentialsError(AuthenticationError):
    code = "invalid_credentials"
    message = "Email or password is incorrect."


class WrongPasswordError(PermissionDeniedError):
    """Not 401: the session is fine, and the page must not sign the person out."""

    code = "wrong_password"
    message = "The password is incorrect. Your account was not deleted."


class SignupFullError(PermissionDeniedError):
    code = "signup_full"
    message = (
        "The beta is full right now, so no new accounts can be made. Thank you for your"
        " interest. Please try again later."
    )


# Held by every registration until it commits, so two cannot both take the last place.
SIGNUP_LOCK_KEY = 0x4167656E746C7901


class RegistrationFailedError(ConflictError):
    code = "registration_failed"
    message = "Could not create an account with these details."


def _find_user(db: Session, email: str) -> User | None:
    return db.scalar(select(User).where(func.lower(User.email) == func.lower(email)))


def _beta_is_full(db: Session) -> bool:
    return db.scalar(select(func.count()).select_from(User)) >= get_settings().max_accounts


def register(db: Session, email: str, password: str, info: RequestInfo) -> tuple[User, str]:
    """Create an account, its personal workspace and first session. Returns user and raw token."""
    if throttle.record_attempt(db, throttle.signup_limits(info.ip)) is None:
        events.log("signup_throttled", info)
        raise RateLimitError()
    if _beta_is_full(db):  # cheap: a full beta pays no hashing
        events.log("signup_full", info)
        raise SignupFullError()
    password_hash = passwords.hash_password(password)  # slow: before the lock, not under it
    limit_write_time(db)
    db.execute(select(func.pg_advisory_xact_lock(SIGNUP_LOCK_KEY)))
    if _beta_is_full(db):  # again under the lock: this count is the one that decides
        events.log("signup_full", info)
        raise SignupFullError()
    if _find_user(db, email) is not None:
        raise RegistrationFailedError()
    user = User(email=email, password_hash=password_hash)
    db.add(user)
    try:
        db.flush()
    except IntegrityError as exc:  # a concurrent registration won the unique index
        db.rollback()
        raise RegistrationFailedError() from exc
    workspaces.add_workspace(db, user.id, workspaces.PERSONAL_WORKSPACE_NAME)
    token = sessions.create_session(db, user)
    db.commit()
    events.log("register", info, user.id)
    return user, token


def login(db: Session, email: str, password: str, info: RequestInfo) -> tuple[User, str]:
    """Check credentials and start a new session. Returns the user and the raw session token."""
    limits = throttle.login_limits(email, info.ip)
    event_ids = throttle.record_attempt(db, limits)
    user = _find_user(db, email)
    user_id = user.id if user else None
    if event_ids is None:
        events.log("login_throttled", info, user_id)
        raise RateLimitError()
    password_ok = passwords.verify_password(user.password_hash if user else None, password)
    if user is None or not password_ok:
        events.log("login_failed", info, user_id)
        raise InvalidCredentialsError()
    throttle.clear_after_login(db, limits, event_ids)
    token = sessions.create_session(db, user)
    db.commit()
    events.log("login_succeeded", info, user.id)
    return user, token


def delete_account(db: Session, user: User, password: str, info: RequestInfo) -> None:
    """Delete the account for good, after its password. Workspaces it alone belongs to go with
    it; it must not be the last owner of a workspace with other members. Usage rows stay, without
    the account (ADR-0005 decision 3). A wrong password counts as a failed login."""
    limits = throttle.login_limits(user.email, info.ip)
    event_ids = throttle.record_attempt(db, limits)
    if event_ids is None:
        events.log("account_delete_throttled", info, user.id)
        raise RateLimitError()
    if not passwords.verify_password(user.password_hash, password):
        events.log("account_delete_failed", info, user.id)
        raise WrongPasswordError()
    throttle.clear_after_login(db, limits, event_ids)
    db.commit()  # the right password: a refusal below must not count as a failed sign-in
    user_id = user.id
    try:
        files = workspaces.leave_all_for_deletion(db, user_id)
        db.delete(user)
        db.commit()
    except Exception:
        db.rollback()
        raise
    knowledge_storage.remove(files)  # after the commit: a file can outlive its record
    events.log("account_deleted", info, user_id)


def logout(db: Session, token: str | None, info: RequestInfo) -> None:
    """Revoke the session if it is active. Safe to call without one."""
    active = sessions.find_active_session(db, token)
    user_id = active.user_id if active else None
    if active is not None:
        active.revoked_at = clock.now()
        db.commit()
    events.log("logout", info, user_id)
