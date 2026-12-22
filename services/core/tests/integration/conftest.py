"""A migrated-or-empty `core` database on a real Postgres."""

from collections.abc import AsyncIterator, Iterator
from pathlib import Path

import pytest
from alembic import command
from alembic.config import Config
from core_api import (
    CLIENT_SECRET,
    ISSUER,
    ORIGIN,
    PASSWORD,
    REGISTRY_YAML,
    Api,
    ManifestsByName,
)
from core_fakes import FakeNotifier
from httpx import ASGITransport, AsyncClient
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncEngine
from testcontainers.core.container import DockerContainer

from core.adapters.cli import NewClient, NewUser, create_client, create_user
from core.adapters.keys.keyring import rotate
from core.adapters.passwords import Argon2Passwords
from core.bootstrap import create_app
from core.settings import CoreSettings
from hub_common.db import DatabaseSettings, create_database_engine
from hub_tools.testing.postgres import (
    DATABASE_NAME,
    PASSWORDS,
    POSTGRES_PORT,
    PostgresStartError,
    start_postgres,
)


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
    return DatabaseSettings.model_validate(
        {
            "host": postgres.get_container_host_ip(),
            "port": postgres.get_exposed_port(POSTGRES_PORT),
            "name": DATABASE_NAME,
            "user": "core_svc",
            "password": PASSWORDS["core"],
        }
    )


ALEMBIC_INI = Path(__file__).parents[2] / "alembic.ini"


@pytest.fixture
def migrated_database(core_database: DatabaseSettings) -> DatabaseSettings:
    """Schema at head with empty tables. The container is shared, so rows are wiped per test."""
    config = Config(str(ALEMBIC_INI))
    config.attributes["database"] = core_database
    command.upgrade(config, "head")
    return core_database


@pytest.fixture
async def engine(migrated_database: DatabaseSettings) -> AsyncIterator[AsyncEngine]:
    engine = create_database_engine(migrated_database)
    async with engine.begin() as conn:
        await conn.execute(
            text(
                "TRUNCATE core.audit_log, core.refresh_tokens, core.login_attempts, core.users, "
                "core.service_clients RESTART IDENTITY CASCADE"
            )
        )
    yield engine
    await engine.dispose()


@pytest.fixture
async def api(
    engine: AsyncEngine, migrated_database: DatabaseSettings, tmp_path: Path
) -> AsyncIterator[Api]:
    rotate(tmp_path)
    registry_file = tmp_path / "registry.yaml"
    registry_file.write_text(REGISTRY_YAML, encoding="utf-8")
    settings = CoreSettings(
        public_origin=ORIGIN, issuer=ISSUER, keys_dir=tmp_path, registry_file=registry_file
    )
    notifier = FakeNotifier()
    app = create_app(settings, migrated_database, notifier, ManifestsByName())
    passwords = Argon2Passwords()

    async def add_user(username: str = "khanh", scopes: tuple[str, ...] = ("hub:read",)) -> None:
        await create_user(
            engine, NewUser(username=username, password=PASSWORD, scopes=scopes), passwords
        )

    async def add_client(client_id: str, scopes: tuple[str, ...]) -> None:
        new = NewClient(client_id=client_id, secret=CLIENT_SECRET, scopes=scopes)
        await create_client(engine, new, passwords)

    transport = ASGITransport(app=app, raise_app_exceptions=False)
    async with AsyncClient(
        transport=transport, base_url=ORIGIN, headers={"Origin": ORIGIN}
    ) as client:
        yield Api(
            client=client,
            engine=engine,
            add_user=add_user,
            add_client=add_client,
            notifier=notifier,
        )
    await app.state.engine.dispose()
