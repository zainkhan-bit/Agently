"""Alembic environment.

The database URL comes from application settings, never from alembic.ini. Tests (and other
callers) may instead pass an open connection via ``config.attributes["connection"]``.
"""

import logging
import sys
from logging.config import fileConfig

from alembic import context
from sqlalchemy import text

from app.core.database import DatabaseNotConfiguredError, get_engine
from app.models import Base

config = context.config

# Only configure logging when run from the CLI; programmatic callers (tests) keep theirs.
if config.config_file_name is not None and config.attributes.get("configure_logger", True):
    fileConfig(config.config_file_name, disable_existing_loggers=False)

target_metadata = Base.metadata


# Held while migrating, so two copies started at once (a restart, a second replica) take turns
# instead of migrating together. Session-level, so it needs a direct connection, not a pooler.
MIGRATION_LOCK_KEY = 0x4167656E746C7902


def _run(connection) -> None:
    context.configure(connection=connection, target_metadata=target_metadata, compare_type=True)
    connection.execute(text("SELECT pg_advisory_lock(:key)"), {"key": MIGRATION_LOCK_KEY})
    try:
        with context.begin_transaction():
            context.run_migrations()
    finally:
        try:
            connection.execute(text("SELECT pg_advisory_unlock(:key)"), {"key": MIGRATION_LOCK_KEY})
        except Exception:  # noqa: BLE001 - a lost connection also ends the lock
            # Keep the migration's own error, not this one.
            logging.getLogger("alembic.env").warning("migration lock not released explicitly")


def run_migrations_online() -> None:
    connection = config.attributes.get("connection")
    if connection is not None:
        _run(connection)
        return
    try:
        engine = get_engine()
    except DatabaseNotConfiguredError:
        sys.exit("DATABASE_URL is not configured; set it in the environment or backend/.env")
    with engine.connect() as connection:
        _run(connection)
        connection.commit()  # the unlock's own transaction


if context.is_offline_mode():
    sys.exit("Offline (--sql) migrations are not supported; run against a database.")
run_migrations_online()
