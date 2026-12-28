"""A migrated `ops` database on a real Postgres, and the app on top of it."""

from collections.abc import AsyncIterator, Iterator
from pathlib import Path

import pytest
from httpx import ASGITransport, AsyncClient
from ops_api import DEFAULT_SCOPES, ISSUER, JWKS_URL, OpsApi
from testcontainers.core.container import DockerContainer

from hub_common.auth import AuthSettings
from hub_common.db import DatabaseSettings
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
def migrated_database(postgres: DockerContainer) -> DatabaseSettings:
    return migrated_service_database("ops", postgres, MIGRATIONS_DIR)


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
