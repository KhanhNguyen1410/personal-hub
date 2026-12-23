"""Alembic environment: async, one schema (`core`), database settings from `HUB_DB_*`."""

from hub_common.db.migrations import run_migrations

run_migrations(schema="core", target_metadata=None)
