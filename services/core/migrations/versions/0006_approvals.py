"""Approval requests; the database is the truth, signals only wake workflows (ADR-012).

Revision ID: 0006
Revises: 0005
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "0006"
down_revision: str | None = "0005"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "approvals",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True),
        sa.Column("kind", sa.Text(), nullable=False),
        sa.Column("title", sa.Text(), nullable=False),
        sa.Column(
            "details", postgresql.JSONB(), nullable=False, server_default=sa.text("'{}'::jsonb")
        ),
        sa.Column("status", sa.Text(), nullable=False),
        sa.Column("workflow_id", sa.Text(), nullable=False),
        sa.Column("idempotency_key", sa.Text(), nullable=False, unique=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("expires_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("decided_at", sa.DateTime(timezone=True)),
        sa.Column("decided_via", sa.Text()),
        sa.CheckConstraint(
            "status IN ('pending', 'approved', 'rejected', 'expired')",
            name="ck_approvals_status",
        ),
        sa.CheckConstraint(
            "decided_via IS NULL OR decided_via IN ('hub', 'telegram')",
            name="ck_approvals_decided_via",
        ),
        schema="core",
    )
    op.create_index(
        "ix_approvals_status_created_at",
        "approvals",
        ["status", sa.text("created_at DESC")],
        schema="core",
    )


def downgrade() -> None:
    op.drop_index("ix_approvals_status_created_at", "approvals", schema="core")
    op.drop_table("approvals", schema="core")
