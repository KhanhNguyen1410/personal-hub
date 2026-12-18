"""Each service role owns its schema and cannot touch anything else."""

from collections.abc import Callable

import pytest
from sqlalchemy import text
from sqlalchemy.exc import DBAPIError, ProgrammingError
from sqlalchemy.ext.asyncio import AsyncEngine
from testcontainers.core.container import DockerContainer

from hub_common.db import DatabaseSettings, create_database_engine

pytestmark = pytest.mark.integration

type ConnectAs = Callable[[str], AsyncEngine]
type Connect = Callable[[DockerContainer, str, str], AsyncEngine]
type Provision = Callable[..., tuple[int, str]]


@pytest.fixture
async def core_private_data(connect_as: ConnectAs) -> None:
    async with connect_as("core").begin() as conn:
        await conn.execute(text("CREATE TABLE IF NOT EXISTS private_data (id int)"))


async def test_service_role_owns_its_schema(connect_as: ConnectAs) -> None:
    async with connect_as("core").begin() as conn:
        await conn.execute(text("CREATE TABLE own_table (id int)"))
        schema = await conn.scalar(
            text("SELECT schemaname FROM pg_tables WHERE tablename = 'own_table'")
        )
    assert schema == "core"


@pytest.mark.parametrize(
    "statement",
    [
        "SELECT * FROM core.private_data",
        "INSERT INTO core.private_data VALUES (1)",
        "CREATE TABLE core.intruder (id int)",
        "CREATE TABLE public.intruder (id int)",
        "CREATE SCHEMA intruder",
    ],
)
@pytest.mark.usefixtures("core_private_data")
async def test_service_role_cannot_leave_its_schema(connect_as: ConnectAs, statement: str) -> None:
    with pytest.raises(ProgrammingError, match="permission denied"):
        async with connect_as("learning").begin() as conn:
            await conn.execute(text(statement))


@pytest.mark.parametrize("service", ["core", "learning", "trading", "ops"])
async def test_every_configured_service_can_log_in(connect_as: ConnectAs, service: str) -> None:
    async with connect_as(service).connect() as conn:
        assert await conn.scalar(text("SELECT current_user")) == f"{service}_svc"


async def test_service_roles_have_no_admin_attributes(connect_as: ConnectAs) -> None:
    query = text(
        "SELECT rolname, rolsuper OR rolcreatedb OR rolcreaterole OR rolbypassrls "
        "FROM pg_roles WHERE rolname LIKE '%\\_svc'"
    )
    async with connect_as("core").connect() as conn:
        is_admin = {name: admin for name, admin in await conn.execute(query)}

    assert is_admin == dict.fromkeys(["core_svc", "learning_svc", "trading_svc", "ops_svc"], False)


async def test_reprovisioning_keeps_data_and_rotates_password(
    fresh_postgres: DockerContainer, connect: Connect, provision: Provision
) -> None:
    async with connect(fresh_postgres, "ops", "test_ops").begin() as conn:
        await conn.execute(text("CREATE TABLE kept (id int)"))
        await conn.execute(text("INSERT INTO kept VALUES (42)"))

    code, stderr = provision(fresh_postgres, "HUB_DB_PASSWORD_OPS=rotated'pw")

    assert code == 0, stderr
    async with connect(fresh_postgres, "ops", "rotated'pw").connect() as conn:
        assert await conn.scalar(text("SELECT id FROM kept")) == 42
    with pytest.raises(DBAPIError, match="password authentication failed"):
        await connect(fresh_postgres, "ops", "test_ops").connect().start()


async def test_reprovisioning_adds_new_service(
    fresh_postgres: DockerContainer, connect: Connect, provision: Provision
) -> None:
    code, stderr = provision(
        fresh_postgres,
        "HUB_DB_SERVICES=core learning trading ops studio",
        "HUB_DB_PASSWORD_STUDIO=test_studio",
    )

    assert code == 0, stderr
    async with connect(fresh_postgres, "studio", "test_studio").connect() as conn:
        assert await conn.scalar(text("SELECT current_schema")) == "studio"


async def test_provision_fails_when_a_password_is_missing(
    fresh_postgres: DockerContainer, connect: Connect, provision: Provision
) -> None:
    # `newsvc` comes before the service whose password is missing: it must not be half-created.
    code, stderr = provision(
        fresh_postgres,
        "-u",  # WATCH: `env` đòi option đứng trước các phép gán biến.
        "HUB_DB_PASSWORD_OPS",
        "HUB_DB_SERVICES=newsvc ops",
        "HUB_DB_PASSWORD_NEWSVC=test_newsvc",
    )

    assert code != 0
    assert "HUB_DB_PASSWORD_OPS" in stderr
    assert await role_count(fresh_postgres, connect, "newsvc_svc") == 0


async def role_count(container: DockerContainer, connect: Connect, role: str) -> int:
    async with connect(container, "core", "p@ss/w:rd'").connect() as conn:
        count = await conn.scalar(
            text("SELECT count(*) FROM pg_roles WHERE rolname = :role"), {"role": role}
        )
    return int(count)


async def test_provision_rejects_invalid_service_name_before_changing_anything(
    fresh_postgres: DockerContainer, connect: Connect, provision: Provision
) -> None:
    code, stderr = provision(
        fresh_postgres,
        "HUB_DB_SERVICES=newsvc bad-name",
        "HUB_DB_PASSWORD_NEWSVC=test_newsvc",
    )

    assert code != 0
    assert "bad-name" in stderr
    assert await role_count(fresh_postgres, connect, "newsvc_svc") == 0


@pytest.mark.parametrize("database", ["postgres", "template1"])
async def test_service_role_cannot_connect_to_maintenance_databases(
    postgres: DockerContainer, database: str
) -> None:
    engine = connect_to(postgres, database)
    try:
        with pytest.raises(DBAPIError, match="permission denied for database"):
            await engine.connect().start()
    finally:
        await engine.dispose()


def connect_to(container: DockerContainer, database: str) -> AsyncEngine:
    settings = DatabaseSettings.model_validate(
        {
            "host": container.get_container_host_ip(),
            "port": container.get_exposed_port(5432),
            "name": database,
            "user": "core_svc",
            "password": "p@ss/w:rd'",
        }
    )
    return create_database_engine(settings)


async def test_reprovisioning_hands_existing_schema_to_its_role(
    fresh_postgres: DockerContainer, connect: Connect, provision: Provision
) -> None:
    # A schema made by hand (owned by the superuser) must not stay out of the role's reach.
    exit_code, output = fresh_postgres.exec(
        ["psql", "-U", "postgres", "-d", "hub", "-c", "CREATE SCHEMA studio"]
    )
    assert exit_code == 0, output

    code, stderr = provision(
        fresh_postgres,
        "HUB_DB_SERVICES=core studio",
        "HUB_DB_PASSWORD_STUDIO=test_studio",
    )

    assert code == 0, stderr
    async with connect(fresh_postgres, "studio", "test_studio").connect() as conn:
        owner = await conn.scalar(
            text("SELECT nspowner::regrole::text FROM pg_namespace WHERE nspname = 'studio'")
        )
    assert owner == "studio_svc"
