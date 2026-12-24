"""Second factor: TOTP devices (secret encrypted by the app) and one-time recovery codes.

Revision ID: 0007
Revises: 0006
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "0007"
down_revision: str | None = "0006"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

SCHEMA = "core"


def _user_id(*, primary_key: bool = False) -> sa.Column[object]:
    return sa.Column(
        "user_id",
        postgresql.UUID(as_uuid=True),
        sa.ForeignKey("core.users.id", ondelete="CASCADE"),
        nullable=False,
        primary_key=primary_key,
    )


def upgrade() -> None:
    op.create_table(
        "user_mfa",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True),
        _user_id(),
        sa.Column("secret_sealed", sa.LargeBinary(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("confirmed_at", sa.DateTime(timezone=True)),
        sa.Column("last_used_step", sa.BigInteger()),
        schema=SCHEMA,
    )
    # One confirmed and one pending device per user: a new phone must work before the old one goes.
    op.create_index(
        "uq_user_mfa_confirmed",
        "user_mfa",
        ["user_id"],
        unique=True,
        schema=SCHEMA,
        postgresql_where=sa.text("confirmed_at IS NOT NULL"),
    )
    op.create_index(
        "uq_user_mfa_pending",
        "user_mfa",
        ["user_id"],
        unique=True,
        schema=SCHEMA,
        postgresql_where=sa.text("confirmed_at IS NULL"),
    )
    op.create_table(
        "mfa_recovery_codes",
        _user_id(primary_key=True),
        sa.Column("code_hash", sa.LargeBinary(), primary_key=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("used_at", sa.DateTime(timezone=True)),
        schema=SCHEMA,
    )


def downgrade() -> None:
    op.drop_table("mfa_recovery_codes", schema=SCHEMA)
    op.drop_index("uq_user_mfa_pending", "user_mfa", schema=SCHEMA)
    op.drop_index("uq_user_mfa_confirmed", "user_mfa", schema=SCHEMA)
    op.drop_table("user_mfa", schema=SCHEMA)
