"""The Temporal role owns its two databases and nothing else (P3 Task 2)."""

from collections.abc import AsyncIterator, Callable

import pytest
from sqlalchemy import text
from sqlalchemy.exc import DBAPIError
from sqlalchemy.ext.asyncio import AsyncEngine
from testcontainers.core.container import DockerContainer

from hub_common.db import DatabaseSettings, create_database_engine
from hub_tools.testing.postgres import (
    DATABASE_NAME,
    PASSWORDS,
    POSTGRES_PORT,
    TEMPORAL_DATABASES,
    TEMPORAL_PASSWORD,
    TEMPORAL_ROLE,
)

pytestmark = pytest.mark.integration

type OpenEngine = Callable[[DockerContainer, str, str, str], AsyncEngine]
type Provision = Callable[..., tuple[int, str]]


@pytest.fixture
async def open_engine() -> AsyncIterator[OpenEngine]:
    engines: list[AsyncEngine] = []

    def build(container: DockerContainer, database: str, user: str, password: str) -> AsyncEngine:
        settings = DatabaseSettings.model_validate(
            {
                "host": container.get_container_host_ip(),
                "port": container.get_exposed_port(POSTGRES_PORT),
                "name": database,
                "user": user,
                "password": password,
            }
        )
        engines.append(create_database_engine(settings))
        return engines[-1]

    yield build
    for engine in engines:
        await engine.dispose()


@pytest.mark.parametrize("database", TEMPORAL_DATABASES)
async def test_temporal_role_owns_its_database_and_can_create_tables(
    postgres: DockerContainer, open_engine: OpenEngine, database: str
) -> None:
    engine = open_engine(postgres, database, TEMPORAL_ROLE, TEMPORAL_PASSWORD)
    async with engine.begin() as conn:
        owner = await conn.scalar(
            text("SELECT datdba::regrole::text FROM pg_database WHERE datname = current_database()")
        )
        await conn.execute(text("CREATE TABLE IF NOT EXISTS public.schema_probe (id int)"))

    assert owner == TEMPORAL_ROLE


async def test_temporal_role_has_no_admin_attributes(
    postgres: DockerContainer, open_engine: OpenEngine
) -> None:
    engine = open_engine(postgres, TEMPORAL_DATABASES[0], TEMPORAL_ROLE, TEMPORAL_PASSWORD)
    async with engine.connect() as conn:
        is_admin = await conn.scalar(
            text(
                "SELECT rolsuper OR rolcreatedb OR rolcreaterole OR rolbypassrls "
                "FROM pg_roles WHERE rolname = current_user"
            )
        )

    assert is_admin is False


@pytest.mark.parametrize("database", TEMPORAL_DATABASES)
async def test_service_role_cannot_connect_to_temporal_databases(
    postgres: DockerContainer, open_engine: OpenEngine, database: str
) -> None:
    engine = open_engine(postgres, database, "core_svc", PASSWORDS["core"])

    with pytest.raises(DBAPIError, match="permission denied for database"):
        await engine.connect().start()


async def test_temporal_role_cannot_connect_to_the_hub_database(
    postgres: DockerContainer, open_engine: OpenEngine
) -> None:
    engine = open_engine(postgres, DATABASE_NAME, TEMPORAL_ROLE, TEMPORAL_PASSWORD)

    with pytest.raises(DBAPIError, match="permission denied for database"):
        await engine.connect().start()


async def test_reprovisioning_keeps_temporal_data(
    fresh_postgres: DockerContainer, open_engine: OpenEngine, provision: Provision
) -> None:
    engine = open_engine(fresh_postgres, "temporal", TEMPORAL_ROLE, TEMPORAL_PASSWORD)
    async with engine.begin() as conn:
        await conn.execute(text("CREATE TABLE kept (id int)"))
        await conn.execute(text("INSERT INTO kept VALUES (7)"))

    code, stderr = provision(fresh_postgres)

    assert code == 0, stderr
    async with engine.connect() as conn:
        assert await conn.scalar(text("SELECT id FROM kept")) == 7


async def test_provision_fails_without_the_temporal_password(
    fresh_postgres: DockerContainer, provision: Provision
) -> None:
    code, stderr = provision(
        fresh_postgres,
        "-u",  # WATCH: `env` đòi option đứng trước các phép gán biến.
        "HUB_DB_PASSWORD_TEMPORAL",
        "HUB_DB_SERVICES=core newsvc",
        "HUB_DB_PASSWORD_NEWSVC=test_newsvc",
    )

    assert code != 0
    assert "HUB_DB_PASSWORD_TEMPORAL" in stderr
