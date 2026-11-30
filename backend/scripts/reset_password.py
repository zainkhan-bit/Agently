"""OPERATOR ONLY: give an account a new one-time password, for the beta's manual reset.

There is no email service yet, so nobody can reset their own password. Follow the process in
docs/RUNBOOK.md ("Resetting a password by hand") first: it says how to make sure the request
really comes from the account's owner. Then, with DATABASE_URL set to the production database
in this shell only:

    .venv\\Scripts\\python -m scripts.reset_password person@example.com --confirm

It sets a random 24-character password, signs the account out everywhere (every session is
revoked), forgets the account's failed sign-ins, and prints the new password once, to this
terminal only. It never logs it. Send it to the account's own email address, and nowhere else.
"""

import argparse
import secrets
import string
import sys

from sqlalchemy import delete, func, select, update
from sqlalchemy.orm import Session

from app.core import clock
from app.core.database import DatabaseNotConfiguredError, get_session_factory
from app.models import AuthThrottleEvent, User, UserSession
from app.modules.identity import passwords, throttle

# Letters and digits without look-alikes (0/O, 1/l/I), so it can be typed from an email.
ALPHABET = "".join(c for c in string.ascii_letters + string.digits if c not in "0O1lI")
LENGTH = 24


def new_password() -> str:
    return "".join(secrets.choice(ALPHABET) for _ in range(LENGTH))


def reset(session: Session, email: str, password: str) -> bool:
    """Set the password and sign the account out everywhere. False when there is no account."""
    user = session.scalar(select(User).where(func.lower(User.email) == email.strip().lower()))
    if user is None:
        return False
    user.password_hash = passwords.hash_password(password)
    session.execute(
        update(UserSession)
        .where(UserSession.user_id == user.id, UserSession.revoked_at.is_(None))
        .values(revoked_at=clock.now())
    )
    # Its failed sign-ins, so the person is not asked to wait or for the human check at once.
    for limit in throttle.login_limits(user.email, "unknown"):
        if limit.scope == throttle.LOGIN_ACCOUNT:
            session.execute(
                delete(AuthThrottleEvent).where(
                    AuthThrottleEvent.scope == limit.scope,
                    AuthThrottleEvent.key_hash == limit.key_hash,
                )
            )
    session.commit()
    return True


def main(args: list[str]) -> int:
    parser = argparse.ArgumentParser(prog="python -m scripts.reset_password")
    parser.add_argument("email")
    parser.add_argument("--confirm", action="store_true", help="really change the password")
    options = parser.parse_args(args)
    if not options.confirm:
        print("Nothing changed. Read docs/RUNBOOK.md, then add --confirm.", file=sys.stderr)
        return 2
    password = new_password()
    try:
        with get_session_factory()() as session:
            found = reset(session, options.email, password)
    except DatabaseNotConfiguredError:
        print("DATABASE_URL is not configured.", file=sys.stderr)
        return 1
    if not found:
        print("No account with that email. Nothing changed.", file=sys.stderr)
        return 1
    print("Password changed; every session of the account is signed out.")
    print("If they failed to sign in from their own network lately, they may wait 15 minutes.")
    print(f"New one-time password (shown once, not stored): {password}")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
