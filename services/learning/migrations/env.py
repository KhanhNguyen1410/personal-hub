"""Alembic environment: async, one schema (`learning`), database settings from `HUB_DB_*`."""

import asyncio

from alembic import context
from sqlalchemy.engine import Connection

from hub_common.db import DatabaseSettings, create_database_engine

VERSION_TABLE_SCHEMA = "learning"

config = context.config


def database_settings() -> DatabaseSettings:
    # Tests hand over settings of a throwaway container; the CLI and the Compose job read env.
    provided = config.attributes.get("database")
    if isinstance(provided, DatabaseSettings):
        return provided
    return DatabaseSettings()  # fields come from HUB_DB_*


def run_migrations(connection: Connection) -> None:
    context.configure(
        connection=connection,
        target_metadata=None,
        version_table_schema=VERSION_TABLE_SCHEMA,
        # WATCH: không autogenerate qua các schema khác; learning_svc chỉ sở hữu schema `learning`.
        include_schemas=False,
    )
    with context.begin_transaction():
        context.run_migrations()


async def run_online() -> None:
    engine = create_database_engine(database_settings())
    try:
        async with engine.connect() as connection:
            await connection.run_sync(run_migrations)
    finally:
        await engine.dispose()


if context.is_offline_mode():
    message = "offline migrations are not supported: they would need a password in a file"
    raise SystemExit(message)

asyncio.run(run_online())
