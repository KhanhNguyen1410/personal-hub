"""Alembic environment: async, one schema (`trading`), database settings from `HUB_DB_*`."""

from hub_common.db.migrations import run_migrations

run_migrations(schema="trading", target_metadata=None)
