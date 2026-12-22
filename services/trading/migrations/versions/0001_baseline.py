"""Baseline: an empty schema, so the migration job has something to apply.

Revision ID: 0001
Revises:
"""

from collections.abc import Sequence

revision: str = "0001"
down_revision: str | None = None
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    """Nothing to create yet; the journal tables arrive in Task 6."""


def downgrade() -> None:
    """Nothing to drop."""
