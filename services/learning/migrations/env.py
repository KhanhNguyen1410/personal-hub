"""Alembic environment: async, one schema (`learning`), database settings from `HUB_DB_*`."""

from hub_common.db.migrations import run_migrations

run_migrations(schema="learning", target_metadata=None)
