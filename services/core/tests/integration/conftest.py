"""A migrated-or-empty `core` database on a real Postgres."""

from collections.abc import AsyncIterator, Iterator
from pathlib import Path

import pytest
from core_api import Api
from core_app import build_api
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncEngine
from testcontainers.core.container import DockerContainer

from hub_common.db import DatabaseSettings, create_database_engine
from hub_tools.testing.postgres import PostgresStartError, start_postgres
from hub_tools.testing.service_db import migrated_service_database, service_database


@pytest.fixture(scope="session")
def postgres() -> Iterator[DockerContainer]:
    try:
        container = start_postgres()
    except PostgresStartError as error:
        pytest.fail(str(error))
    try:
        yield container
    finally:
        container.stop()


@pytest.fixture
def core_database(postgres: DockerContainer) -> DatabaseSettings:
    """Settings that log in as `core_svc` to the server above."""
    return service_database("core", postgres)


MIGRATIONS_DIR = Path(__file__).parents[2] / "migrations"


@pytest.fixture
def migrated_database(postgres: DockerContainer) -> DatabaseSettings:
    """Schema at head with empty tables. The container is shared, so rows are wiped per test."""
    return migrated_service_database("core", postgres, MIGRATIONS_DIR)


@pytest.fixture
async def engine(migrated_database: DatabaseSettings) -> AsyncIterator[AsyncEngine]:
    engine = create_database_engine(migrated_database)
    async with engine.begin() as conn:
        await conn.execute(
            text(
                "TRUNCATE core.audit_log, core.refresh_tokens, core.login_attempts, core.users, "
                "core.service_clients, core.notifications, core.approvals RESTART IDENTITY CASCADE"
            )
        )
    yield engine
    await engine.dispose()


@pytest.fixture
async def api(
    engine: AsyncEngine, migrated_database: DatabaseSettings, tmp_path: Path
) -> AsyncIterator[Api]:
    async with build_api(engine, migrated_database, tmp_path) as built:
        yield built
