"""The Alembic environment shared by the services: async, one schema per service."""

import asyncio

from alembic import context
from sqlalchemy import MetaData
from sqlalchemy.engine import Connection

from hub_common.db.engine import create_database_engine
from hub_common.db.settings import DatabaseSettings


def _database_settings() -> DatabaseSettings:
    # Tests hand over settings of a throwaway container; the CLI and the Compose job read env.
    provided = context.config.attributes.get("database")
    if isinstance(provided, DatabaseSettings):
        return provided
    return DatabaseSettings()  # fields come from HUB_DB_*


def _run_sync(connection: Connection, schema: str, target_metadata: MetaData | None) -> None:
    context.configure(
        connection=connection,
        target_metadata=target_metadata,
        version_table_schema=schema,
        # WATCH: không autogenerate qua các schema khác; `<service>_svc` chỉ sở hữu schema của nó.
        include_schemas=False,
    )
    with context.begin_transaction():
        context.run_migrations()


async def _run_online(schema: str, target_metadata: MetaData | None) -> None:
    engine = create_database_engine(_database_settings())
    try:
        async with engine.connect() as connection:
            await connection.run_sync(_run_sync, schema, target_metadata)
    finally:
        await engine.dispose()


def run_migrations(*, schema: str, target_metadata: MetaData | None) -> None:
    """Body of a service's `migrations/env.py`.

    # LEARN: giống `Flyway.configure().schemas(...)`: mỗi service một schema và một bảng version.
    """
    if context.is_offline_mode():
        message = "offline migrations are not supported: they would need a password in a file"
        raise SystemExit(message)
    asyncio.run(_run_online(schema, target_metadata))
