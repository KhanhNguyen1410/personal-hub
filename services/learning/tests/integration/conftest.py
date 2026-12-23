"""A migrated `learning` database on a real Postgres, and the app on top of it."""

from collections.abc import AsyncIterator, Iterator
from pathlib import Path
from typing import Any

import pytest
from httpx import ASGITransport, AsyncClient
from learning_api import DEFAULT_SCOPES, ISSUER, JWKS_URL, LearningApi
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncEngine
from testcontainers.core.container import DockerContainer

from hub_common.auth import AuthSettings
from hub_common.db import DatabaseSettings, create_database_engine
from hub_common.testing.tokens import TokenFactory
from hub_tools.testing.postgres import PostgresStartError, start_postgres
from hub_tools.testing.service_db import migrated_service_database, service_database
from learning.bootstrap import create_app
from learning.settings import LearningSettings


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
def learning_database(postgres: DockerContainer) -> DatabaseSettings:
    """Settings that log in as `learning_svc` to the server above."""
    return service_database("learning", postgres)


MIGRATIONS_DIR = Path(__file__).parents[2] / "migrations"


@pytest.fixture
def migrated_database(postgres: DockerContainer) -> DatabaseSettings:
    """Schema at head. The container is shared, so tables are wiped per test."""
    return migrated_service_database("learning", postgres, MIGRATIONS_DIR)


@pytest.fixture
async def engine(migrated_database: DatabaseSettings) -> AsyncIterator[AsyncEngine]:
    engine = create_database_engine(migrated_database)
    async with engine.begin() as conn:
        await conn.execute(text("TRUNCATE learning.tasks, learning.notes, learning.documents"))
    yield engine
    await engine.dispose()


@pytest.fixture
def settings(request: pytest.FixtureRequest, tmp_path: Path) -> LearningSettings:
    """Default settings on a private files directory.

    A test changes them with `@pytest.mark.parametrize("settings", [{...}], indirect=True)`.
    """
    overrides: dict[str, Any] = getattr(request, "param", {})
    return LearningSettings(files_dir=tmp_path, **overrides)


@pytest.fixture
async def api(
    engine: AsyncEngine, migrated_database: DatabaseSettings, settings: LearningSettings
) -> AsyncIterator[LearningApi]:
    tokens = TokenFactory(ISSUER)
    app = create_app(
        settings,
        migrated_database,
        AuthSettings(jwks_url=JWKS_URL, issuer=ISSUER),
        tokens.key_source(),
    )

    def auth(*scopes: str) -> dict[str, str]:
        return {"Authorization": f"Bearer {tokens.issue(scopes=scopes or DEFAULT_SCOPES)}"}

    transport = ASGITransport(app=app, raise_app_exceptions=False)
    async with AsyncClient(transport=transport, base_url="http://test") as client:
        yield LearningApi(
            client=client,
            engine=engine,
            tokens=tokens,
            auth=auth,
            files_dir=settings.files_dir,
            app=app,
        )
    await app.state.engine.dispose()
