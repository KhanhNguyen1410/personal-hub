"""Component statuses, incidents and the playbook runs of each.

Revision ID: 0002
Revises: 0001
"""

from collections.abc import Sequence
from typing import Any

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "0002"
down_revision: str | None = "0001"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

SCHEMA = "ops"
INCIDENT_STATUSES = (
    "status IN ('awaiting_approval', 'restarting', 'restarted', 'recovered', 'declined', "
    "'expired', 'failed')"
)
RUN_STATUSES = "status IN ('running', 'restarted', 'refused', 'busy', 'failed')"


def _timestamp(name: str, *, nullable: bool = False) -> sa.Column[Any]:
    return sa.Column(name, sa.DateTime(timezone=True), nullable=nullable)


def upgrade() -> None:
    op.create_table(
        "component_status",
        sa.Column("component", sa.Text(), primary_key=True),
        sa.Column("healthy", sa.Boolean(), nullable=False),
        sa.Column("misses", sa.Integer(), nullable=False),
        sa.Column("detail", sa.Text(), nullable=False),
        _timestamp("checked_at"),
        _timestamp("changed_at"),
        schema=SCHEMA,
    )
    op.create_table(
        "incidents",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True),
        sa.Column("component", sa.Text(), nullable=False),
        sa.Column("status", sa.Text(), nullable=False),
        sa.Column("detail", sa.Text(), nullable=False),
        sa.Column("workflow_id", sa.Text(), nullable=False),
        sa.Column("approval_id", postgresql.UUID(as_uuid=True)),
        _timestamp("opened_at"),
        _timestamp("closed_at", nullable=True),
        sa.CheckConstraint(INCIDENT_STATUSES, name="ck_incidents_status"),
        schema=SCHEMA,
    )
    op.create_index(
        "uq_incidents_open_component",
        "incidents",
        ["component"],
        unique=True,
        schema=SCHEMA,
        postgresql_where=sa.text("closed_at IS NULL"),
    )
    op.create_index(
        "ix_incidents_opened",
        "incidents",
        [sa.text("opened_at DESC"), sa.text("id DESC")],
        schema=SCHEMA,
    )
    op.create_table(
        "playbook_runs",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True),
        sa.Column(
            "incident_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey(f"{SCHEMA}.incidents.id", name="fk_playbook_runs_incident"),
            nullable=False,
        ),
        sa.Column("playbook", sa.Text(), nullable=False),
        sa.Column("service", sa.Text(), nullable=False),
        sa.Column("approval_id", postgresql.UUID(as_uuid=True), nullable=False),
        _timestamp("requested_at"),
        _timestamp("finished_at", nullable=True),
        sa.Column("status", sa.Text(), nullable=False),
        sa.Column("reason", sa.Text()),
        sa.CheckConstraint(RUN_STATUSES, name="ck_playbook_runs_status"),
        schema=SCHEMA,
    )
    op.create_index(
        "ix_playbook_runs_incident",
        "playbook_runs",
        ["incident_id", "requested_at"],
        schema=SCHEMA,
    )


def downgrade() -> None:
    op.drop_table("playbook_runs", schema=SCHEMA)
    op.drop_table("incidents", schema=SCHEMA)
    op.drop_table("component_status", schema=SCHEMA)
