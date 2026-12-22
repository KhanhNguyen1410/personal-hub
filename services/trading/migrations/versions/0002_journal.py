"""Trade journal, risk state and account snapshot.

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

SCHEMA = "trading"
LIVE = "status IN ('awaiting_approval', 'placing', 'open', 'unknown')"
STATUSES = (
    "status IN ('rejected_by_risk', 'awaiting_approval', 'declined', 'cancelled_stale', "
    "'placing', 'open', 'closed', 'failed', 'unknown')"
)


def _timestamp(name: str, *, nullable: bool = True) -> sa.Column[Any]:
    return sa.Column(name, sa.DateTime(timezone=True), nullable=nullable)


def upgrade() -> None:
    op.create_table(
        "trades",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True),
        sa.Column("symbol", sa.Text(), nullable=False),
        sa.Column("side", sa.Text(), nullable=False),
        sa.Column("strategy", sa.Text(), nullable=False),
        sa.Column("status", sa.Text(), nullable=False),
        _timestamp("candle_open_at", nullable=False),
        sa.Column("entry_price", sa.Numeric()),
        sa.Column("stop_loss", sa.Numeric()),
        sa.Column("take_profit", sa.Numeric()),
        sa.Column("qty", sa.Numeric()),
        sa.Column("leverage", sa.Integer()),
        sa.Column("client_order_id", sa.Text()),
        sa.Column("exchange_order_id", sa.Text()),
        sa.Column("approval_id", postgresql.UUID(as_uuid=True)),
        sa.Column("reject_reason", sa.Text()),
        sa.Column("realized_pnl", sa.Numeric()),
        sa.Column("fees", sa.Numeric()),
        _timestamp("opened_at"),
        _timestamp("closed_at"),
        sa.Column("version", sa.Integer(), nullable=False, server_default=sa.text("1")),
        _timestamp("created_at", nullable=False),
        _timestamp("updated_at", nullable=False),
        sa.CheckConstraint("side IN ('buy', 'sell')", name="ck_trades_side"),
        sa.CheckConstraint(STATUSES, name="ck_trades_status"),
        sa.UniqueConstraint("symbol", "strategy", "candle_open_at", name="uq_trades_signal"),
        sa.UniqueConstraint("client_order_id", name="uq_trades_client_order_id"),
        schema=SCHEMA,
    )
    op.create_index(
        "uq_trades_live_symbol",
        "trades",
        ["symbol"],
        unique=True,
        schema=SCHEMA,
        postgresql_where=sa.text(LIVE),
    )
    op.create_index(
        "ix_trades_created_at_id",
        "trades",
        [sa.text("created_at DESC"), sa.text("id DESC")],
        schema=SCHEMA,
    )
    op.create_table(
        "trade_events",
        sa.Column("id", sa.Integer(), primary_key=True, autoincrement=True),
        sa.Column(
            "trade_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("trading.trades.id"),
            nullable=False,
        ),
        _timestamp("at", nullable=False),
        sa.Column("kind", sa.Text(), nullable=False),
        sa.Column("detail", postgresql.JSONB(), nullable=False),
        schema=SCHEMA,
    )
    op.create_index(
        "ix_trade_events_trade_id_id", "trade_events", ["trade_id", "id"], schema=SCHEMA
    )
    op.create_table(
        "risk_days",
        sa.Column("day", sa.Date(), primary_key=True),
        sa.Column("start_equity", sa.Numeric(), nullable=False),
        schema=SCHEMA,
    )
    op.create_table(
        "halt_state",
        sa.Column("id", sa.SmallInteger(), primary_key=True),
        sa.Column("halted", sa.Boolean(), nullable=False),
        sa.Column("halt_id", postgresql.UUID(as_uuid=True)),
        _timestamp("halted_at"),
        sa.Column("halted_by", sa.Text()),
        _timestamp("released_at"),
        sa.CheckConstraint("id = 1", name="ck_halt_state_singleton"),
        schema=SCHEMA,
    )
    op.create_table(
        "account_snapshot",
        sa.Column("id", sa.SmallInteger(), primary_key=True),
        _timestamp("taken_at", nullable=False),
        sa.Column("equity", sa.Numeric(), nullable=False),
        sa.Column("available", sa.Numeric(), nullable=False),
        sa.Column("positions", postgresql.JSONB(), nullable=False),
        sa.CheckConstraint("id = 1", name="ck_account_snapshot_singleton"),
        schema=SCHEMA,
    )


def downgrade() -> None:
    op.drop_table("account_snapshot", schema=SCHEMA)
    op.drop_table("halt_state", schema=SCHEMA)
    op.drop_table("risk_days", schema=SCHEMA)
    op.drop_table("trade_events", schema=SCHEMA)
    op.drop_table("trades", schema=SCHEMA)
