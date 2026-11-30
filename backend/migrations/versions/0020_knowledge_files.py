"""knowledge files in the database

Revision ID: 0020
Revises: 0019
Create Date: 2026-11-30

Additive. With KNOWLEDGE_FILE_STORE=database, uploaded files are kept here instead of on the
API's disk, so that a worker running as a separate service can read them. A row goes with its
source (ON DELETE CASCADE). Empty while the store is the disk.
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0020"
down_revision: str | None = "0019"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "knowledge_files",
        sa.Column("storage_name", sa.String(length=32), nullable=False),
        sa.Column("content", sa.LargeBinary(), nullable=False),
        sa.ForeignKeyConstraint(
            ["storage_name"], ["knowledge_sources.storage_name"], ondelete="CASCADE"
        ),
        sa.PrimaryKeyConstraint("storage_name"),
    )


def downgrade() -> None:
    op.drop_table("knowledge_files")
