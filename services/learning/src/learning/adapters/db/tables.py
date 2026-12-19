"""Tables of schema `learning`. SQLAlchemy Core, no ORM: repositories map rows by hand."""

import uuid

from sqlalchemy import (
    BigInteger,
    CheckConstraint,
    Column,
    Date,
    DateTime,
    Index,
    Integer,
    MetaData,
    Table,
    Text,
    UniqueConstraint,
    text,
)
from sqlalchemy.dialects.postgresql import UUID

SCHEMA = "learning"
metadata = MetaData(schema=SCHEMA)

tasks = Table(
    "tasks",
    metadata,
    Column("id", UUID(as_uuid=True), primary_key=True, default=uuid.uuid4),
    Column("title", Text, nullable=False),
    Column("description", Text, nullable=False),
    Column("status", Text, nullable=False),
    Column("position", BigInteger, nullable=False),
    Column("due_date", Date),
    Column("version", Integer, nullable=False, server_default=text("1")),
    Column("created_at", DateTime(timezone=True), nullable=False),
    Column("updated_at", DateTime(timezone=True), nullable=False),
    CheckConstraint("status IN ('todo', 'doing', 'done')", name="ck_tasks_status"),
    # WATCH: phải DEFERRABLE. Unique thường kiểm từng dòng, nên một UPDATE đánh số lại cả cột sẽ
    # đụng chính nó ở giữa chừng; DEFERRABLE chỉ kiểm khi câu lệnh kết thúc.
    UniqueConstraint(
        "status",
        "position",
        name="uq_tasks_status_position",
        deferrable=True,
        initially="IMMEDIATE",
    ),
)

notes = Table(
    "notes",
    metadata,
    Column("id", UUID(as_uuid=True), primary_key=True, default=uuid.uuid4),
    Column("title", Text, nullable=False),
    Column("body", Text, nullable=False),
    Column("version", Integer, nullable=False, server_default=text("1")),
    Column("created_at", DateTime(timezone=True), nullable=False),
    Column("updated_at", DateTime(timezone=True), nullable=False),
)
Index(
    "ix_notes_updated_at_id",
    notes.c.updated_at.desc(),
    notes.c.id.desc(),
)
