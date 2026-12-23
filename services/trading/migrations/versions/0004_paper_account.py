"""Paper account: cash, leverage, orders and positions (ADR-019).

Revision ID: 0004
Revises: 0003
"""

from collections.abc import Sequence
from typing import Any

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "0004"
down_revision: str | None = "0003"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

SCHEMA = "trading"
CLOSED_TOGETHER = (
    "num_nonnulls(closed_at, exit_price, exit_reason, fees, pnl) IN (0, 5)"  # all or nothing
)


def _timestamp(name: str, *, nullable: bool = False) -> sa.Column[Any]:
    return sa.Column(name, sa.DateTime(timezone=True), nullable=nullable)


def _money(name: str, *, nullable: bool = False) -> sa.Column[Any]:
    return sa.Column(name, sa.Numeric(), nullable=nullable)


def upgrade() -> None:
    op.create_table(
        "paper_account",
        sa.Column("id", sa.SmallInteger(), primary_key=True),
        _money("cash"),
        _timestamp("started_at"),
        sa.CheckConstraint("id = 1", name="ck_paper_account_singleton"),
        schema=SCHEMA,
    )
    op.create_table(
        "paper_leverage",
        sa.Column("symbol", sa.Text(), primary_key=True),
        sa.Column("leverage", sa.Integer(), nullable=False),
        sa.CheckConstraint("leverage >= 1", name="ck_paper_leverage_positive"),
        schema=SCHEMA,
    )
    op.create_table(
        "paper_orders",
        sa.Column("client_order_id", sa.String(32), primary_key=True),
        sa.Column("symbol", sa.Text(), nullable=False),
        sa.Column("side", sa.Text(), nullable=False),
        sa.Column("kind", sa.Text(), nullable=False),
        _money("qty"),
        _money("price"),
        _timestamp("filled_at"),
        sa.CheckConstraint("side IN ('buy', 'sell')", name="ck_paper_orders_side"),
        sa.CheckConstraint("kind IN ('entry', 'close')", name="ck_paper_orders_kind"),
        schema=SCHEMA,
    )
    op.create_table(
        "paper_positions",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True),
        sa.Column("symbol", sa.Text(), nullable=False),
        sa.Column("side", sa.Text(), nullable=False),
        _money("qty"),
        _money("entry_price"),
        _money("stop_loss"),
        _money("take_profit"),
        sa.Column("leverage", sa.Integer(), nullable=False),
        _timestamp("opened_at"),
        _timestamp("checked_until"),
        _timestamp("closed_at", nullable=True),
        _money("exit_price", nullable=True),
        sa.Column("exit_reason", sa.Text()),
        _money("fees", nullable=True),
        _money("pnl", nullable=True),
        sa.CheckConstraint("side IN ('buy', 'sell')", name="ck_paper_positions_side"),
        sa.CheckConstraint("qty > 0", name="ck_paper_positions_qty"),
        sa.CheckConstraint(
            "exit_reason IN ('stop_loss', 'take_profit', 'manual')",
            name="ck_paper_positions_exit_reason",
        ),
        sa.CheckConstraint(CLOSED_TOGETHER, name="ck_paper_positions_closed_together"),
        schema=SCHEMA,
    )
    op.create_index(
        "uq_paper_positions_open_symbol",
        "paper_positions",
        ["symbol"],
        unique=True,
        schema=SCHEMA,
        postgresql_where=sa.text("closed_at IS NULL"),
    )
    op.create_index(
        "ix_paper_positions_symbol_closed_at",
        "paper_positions",
        ["symbol", "closed_at"],
        schema=SCHEMA,
    )


def downgrade() -> None:
    op.drop_table("paper_positions", schema=SCHEMA)
    op.drop_table("paper_orders", schema=SCHEMA)
    op.drop_table("paper_leverage", schema=SCHEMA)
    op.drop_table("paper_account", schema=SCHEMA)
