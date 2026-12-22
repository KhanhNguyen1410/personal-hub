"""Seed the single `halt_state` row, unhalted.

`transition(→placing)` locks this row `FOR SHARE`; without a row there is nothing to lock and a
release could slip between the check and the order. Idempotent: an existing row (maybe halted)
is kept.

Revision ID: 0003
Revises: 0002
"""

from collections.abc import Sequence

from alembic import op

revision: str = "0003"
down_revision: str | None = "0002"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    # WATCH: ON CONFLICT DO NOTHING: chạy lại migration không được tắt kill switch đang bật.
    op.execute(
        "INSERT INTO trading.halt_state (id, halted) VALUES (1, false) ON CONFLICT DO NOTHING"
    )


def downgrade() -> None:
    """Keep the row: it is data, not schema, and deleting it could drop a live halt.

    0002's downgrade drops the table anyway.
    """
