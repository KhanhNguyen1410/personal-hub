"""Tables of schema `ops`. SQLAlchemy Core, no ORM: repositories map rows by hand.

The migrations are the source of the schema; keep both in step.
"""

import uuid
from typing import Final

from sqlalchemy import (
    Boolean,
    CheckConstraint,
    Column,
    DateTime,
    ForeignKey,
    Index,
    Integer,
    MetaData,
    Table,
    Text,
    text,
)
from sqlalchemy.dialects.postgresql import UUID

SCHEMA: Final = "ops"
OPEN_INCIDENT_INDEX: Final = "uq_incidents_open_component"
metadata = MetaData(schema=SCHEMA)

component_status = Table(
    "component_status",
    metadata,
    Column("component", Text, primary_key=True),
    Column("healthy", Boolean, nullable=False),
    Column("misses", Integer, nullable=False),
    Column("detail", Text, nullable=False),
    Column("checked_at", DateTime(timezone=True), nullable=False),
    Column("changed_at", DateTime(timezone=True), nullable=False),
)

incidents = Table(
    "incidents",
    metadata,
    Column("id", UUID(as_uuid=True), primary_key=True, default=uuid.uuid4),
    Column("component", Text, nullable=False),
    Column("status", Text, nullable=False),
    Column("detail", Text, nullable=False),
    Column("workflow_id", Text, nullable=False),
    Column("approval_id", UUID(as_uuid=True)),
    Column("opened_at", DateTime(timezone=True), nullable=False),
    Column("closed_at", DateTime(timezone=True)),
    CheckConstraint(
        "status IN ('awaiting_approval', 'restarting', 'restarted', 'recovered', 'declined', "
        "'expired', 'failed')",
        name="ck_incidents_status",
    ),
)
# LEARN: unique index một phần: chỉ các sự cố đang mở tranh nhau một component, nên database tự bảo
# đảm mỗi service có nhiều nhất một sự cố mở, dù hai tiến trình ghi cùng lúc.
Index(
    OPEN_INCIDENT_INDEX,
    incidents.c.component,
    unique=True,
    postgresql_where=text("closed_at IS NULL"),
)
Index("ix_incidents_opened", incidents.c.opened_at.desc(), incidents.c.id.desc())

playbook_runs = Table(
    "playbook_runs",
    metadata,
    Column("id", UUID(as_uuid=True), primary_key=True, default=uuid.uuid4),
    Column(
        "incident_id",
        UUID(as_uuid=True),
        ForeignKey("ops.incidents.id", name="fk_playbook_runs_incident"),
        nullable=False,
    ),
    Column("playbook", Text, nullable=False),
    Column("service", Text, nullable=False),
    Column("approval_id", UUID(as_uuid=True), nullable=False),
    Column("requested_at", DateTime(timezone=True), nullable=False),
    Column("finished_at", DateTime(timezone=True)),
    Column("status", Text, nullable=False),
    Column("reason", Text),
    CheckConstraint(
        "status IN ('running', 'restarted', 'refused', 'busy', 'failed')",
        name="ck_playbook_runs_status",
    ),
)
Index("ix_playbook_runs_incident", playbook_runs.c.incident_id, playbook_runs.c.requested_at)
