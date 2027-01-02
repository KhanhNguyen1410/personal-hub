"""A migrated `ops` database on a real Postgres, and the app on top of it."""

import asyncio
from collections.abc import AsyncIterator, Iterator
from pathlib import Path

import pytest
from httpx import ASGITransport, AsyncClient
from ops_api import DEFAULT_SCOPES, ISSUER, JWKS_URL, OpsApi
from sqlalchemy import text
from testcontainers.core.container import DockerContainer

from hub_common.auth import AuthSettings
from hub_common.db import DatabaseSettings, create_database_engine
from hub_common.testing.tokens import TokenFactory
from hub_tools.testing.postgres import PostgresStartError, start_postgres
from hub_tools.testing.service_db import migrated_service_database, service_database
from ops.bootstrap import create_app
from ops.settings import OpsSettings

MIGRATIONS_DIR = Path(__file__).parents[2] / "migrations"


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
def ops_database(postgres: DockerContainer) -> DatabaseSettings:
    """Settings that log in as `ops_svc` to the server above."""
    return service_database("ops", postgres)


@pytest.fixture
async def migrated_database(postgres: DockerContainer) -> DatabaseSettings:
    """The schema at head, without the rows of the test before."""
    # In a thread: Alembic's `env.py` calls asyncio.run, which refuses a running loop.
    database = await asyncio.to_thread(migrated_service_database, "ops", postgres, MIGRATIONS_DIR)
    engine = create_database_engine(database)
    async with engine.begin() as conn:
        await conn.execute(text("TRUNCATE ops.playbook_runs, ops.incidents, ops.component_status"))
    await engine.dispose()
    return database


@pytest.fixture
async def api(migrated_database: DatabaseSettings) -> AsyncIterator[OpsApi]:
    tokens = TokenFactory(ISSUER)
    app = create_app(
        OpsSettings(),
        migrated_database,
        AuthSettings(jwks_url=JWKS_URL, issuer=ISSUER),
        tokens.key_source(),
    )

    def auth(*scopes: str) -> dict[str, str]:
        return {"Authorization": f"Bearer {tokens.issue(scopes=scopes or DEFAULT_SCOPES)}"}

    transport = ASGITransport(app=app, raise_app_exceptions=False)
    async with AsyncClient(transport=transport, base_url="http://test") as client:
        yield OpsApi(client=client, auth=auth)
    await app.state.engine.dispose()
