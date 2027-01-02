"""Alembic environment: async, one schema (`ops`), database settings from `HUB_DB_*`."""

from hub_common.db.migrations import run_migrations

run_migrations(schema="ops", target_metadata=None)
