"""Tables of schema `trading`. SQLAlchemy Core, no ORM: repositories map rows by hand.

WATCH: money columns are `numeric` (unbounded), never `float8`: a float column rounds a price in
silence. The migration `0002_journal.py` is the source of the schema; keep both in step.
"""

import uuid

from sqlalchemy import (
    Boolean,
    CheckConstraint,
    Column,
    Date,
    DateTime,
    ForeignKey,
    Index,
    Integer,
    MetaData,
    Numeric,
    SmallInteger,
    Table,
    Text,
    UniqueConstraint,
    text,
)
from sqlalchemy.dialects.postgresql import JSONB, UUID

SCHEMA = "trading"
# `halt_state` and `account_snapshot` hold exactly one row, with this id.
SINGLETON_ID = 1
metadata = MetaData(schema=SCHEMA)

trades = Table(
    "trades",
    metadata,
    Column("id", UUID(as_uuid=True), primary_key=True, default=uuid.uuid4),
    Column("symbol", Text, nullable=False),
    Column("side", Text, nullable=False),
    Column("strategy", Text, nullable=False),
    Column("status", Text, nullable=False),
    Column("candle_open_at", DateTime(timezone=True), nullable=False),
    Column("entry_price", Numeric),
    Column("stop_loss", Numeric),
    Column("take_profit", Numeric),
    Column("qty", Numeric),
    Column("leverage", Integer),
    Column("client_order_id", Text),
    Column("exchange_order_id", Text),
    Column("approval_id", UUID(as_uuid=True)),
    Column("reject_reason", Text),
    Column("realized_pnl", Numeric),
    Column("fees", Numeric),
    Column("opened_at", DateTime(timezone=True)),
    Column("closed_at", DateTime(timezone=True)),
    Column("version", Integer, nullable=False, server_default=text("1")),
    Column("created_at", DateTime(timezone=True), nullable=False),
    Column("updated_at", DateTime(timezone=True), nullable=False),
    CheckConstraint("side IN ('buy', 'sell')", name="ck_trades_side"),
    CheckConstraint(
        "status IN ('rejected_by_risk', 'awaiting_approval', 'declined', 'cancelled_stale', "
        "'placing', 'open', 'closed', 'failed', 'unknown')",
        name="ck_trades_status",
    ),
    UniqueConstraint("symbol", "strategy", "candle_open_at", name="uq_trades_signal"),
    UniqueConstraint("client_order_id", name="uq_trades_client_order_id"),
)
# LEARN: unique index một phần: chỉ các dòng "sống" tranh nhau một cặp. Dòng đã kết thúc không
# chiếm chỗ, nên database tự bảo đảm một lệnh sống mỗi cặp dù hai tiến trình chạy đồng thời.
Index(
    "uq_trades_live_symbol",
    trades.c.symbol,
    unique=True,
    postgresql_where=text("status IN ('awaiting_approval', 'placing', 'open', 'unknown')"),
)
Index("ix_trades_created_at_id", trades.c.created_at.desc(), trades.c.id.desc())

trade_events = Table(
    "trade_events",
    metadata,
    Column("id", Integer, primary_key=True, autoincrement=True),
    Column("trade_id", UUID(as_uuid=True), ForeignKey("trading.trades.id"), nullable=False),
    Column("at", DateTime(timezone=True), nullable=False),
    Column("kind", Text, nullable=False),
    Column("detail", JSONB, nullable=False),
)
Index("ix_trade_events_trade_id_id", trade_events.c.trade_id, trade_events.c.id)

risk_days = Table(
    "risk_days",
    metadata,
    Column("day", Date, primary_key=True),
    Column("start_equity", Numeric, nullable=False),
)

halt_state = Table(
    "halt_state",
    metadata,
    Column("id", SmallInteger, primary_key=True),
    Column("halted", Boolean, nullable=False),
    Column("halt_id", UUID(as_uuid=True)),
    Column("halted_at", DateTime(timezone=True)),
    Column("halted_by", Text),
    Column("released_at", DateTime(timezone=True)),
    CheckConstraint("id = 1", name="ck_halt_state_singleton"),
)

account_snapshot = Table(
    "account_snapshot",
    metadata,
    Column("id", SmallInteger, primary_key=True),
    Column("taken_at", DateTime(timezone=True), nullable=False),
    Column("equity", Numeric, nullable=False),
    Column("available", Numeric, nullable=False),
    Column("positions", JSONB, nullable=False),
    CheckConstraint("id = 1", name="ck_account_snapshot_singleton"),
)
