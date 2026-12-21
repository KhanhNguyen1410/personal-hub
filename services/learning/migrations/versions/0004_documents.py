"""Uploaded documents (the bytes live on a volume, this is only the record).

Revision ID: 0004
Revises: 0003
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "0004"
down_revision: str | None = "0003"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "documents",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True),
        sa.Column("name", sa.Text(), nullable=False),
        sa.Column("content_type", sa.Text(), nullable=False),
        sa.Column("size_bytes", sa.BigInteger(), nullable=False),
        sa.Column("sha256", sa.Text(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        schema="learning",
    )
    op.create_index(
        "ix_documents_created_at_id",
        "documents",
        [sa.text("created_at DESC"), sa.text("id DESC")],
        schema="learning",
    )


def downgrade() -> None:
    op.drop_index("ix_documents_created_at_id", table_name="documents", schema="learning")
    op.drop_table("documents", schema="learning")
