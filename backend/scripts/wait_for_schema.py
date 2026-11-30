"""Wait until the database schema is at the newest migration, then exit 0.

The worker runs this before it starts (start.sh): only the API service migrates, and a worker
that started on an older schema could fail on a new column. Gives up with exit 1 after
SCHEMA_WAIT_SECONDS (default 600), so the platform restarts it. Never prints the database URL.

    .venv\\Scripts\\python -m scripts.wait_for_schema
"""

import logging
import os
import sys
import time
from pathlib import Path

from alembic.config import Config
from alembic.runtime.migration import MigrationContext
from alembic.script import ScriptDirectory
from sqlalchemy.exc import SQLAlchemyError

from app.core.database import DatabaseNotConfiguredError, get_engine

logger = logging.getLogger("scripts.wait_for_schema")
BACKEND = Path(__file__).resolve().parents[1]


def newest() -> set[str]:
    return set(ScriptDirectory.from_config(Config(str(BACKEND / "alembic.ini"))).get_heads())


def current() -> set[str]:
    with get_engine().connect() as connection:
        return set(MigrationContext.configure(connection).get_current_heads())


def wait(limit_seconds: float, pause_seconds: float = 5.0) -> bool:
    heads = newest()
    deadline = time.monotonic() + limit_seconds
    while True:
        try:
            if current() == heads:
                return True
            logger.info("waiting for the API to migrate the database")
        except DatabaseNotConfiguredError:
            raise
        except (SQLAlchemyError, OSError) as error:  # the database may still be starting
            logger.info("database not reachable yet (%s)", type(error).__name__)
        if time.monotonic() >= deadline:
            return False
        time.sleep(pause_seconds)


def main() -> int:
    logging.basicConfig(level=logging.INFO, format="%(levelname)s %(name)s %(message)s")
    try:
        ready = wait(float(os.environ.get("SCHEMA_WAIT_SECONDS", "600")))
    except DatabaseNotConfiguredError:
        logger.error("DATABASE_URL is not configured")
        return 1
    if not ready:
        logger.error("the database schema is not current; is the API service running?")
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
