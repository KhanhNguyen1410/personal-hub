"""Each service role owns its schema and cannot touch anything else."""

from collections.abc import Callable
from pathlib import Path

import pytest
from sqlalchemy import text
from sqlalchemy.exc import DBAPIError, ProgrammingError
from sqlalchemy.ext.asyncio import AsyncEngine
from testcontainers.core.container import DockerContainer

pytestmark = pytest.mark.integration

type ConnectAs = Callable[[str], AsyncEngine]
type Connect = Callable[[DockerContainer, str, str], AsyncEngine]
type Provision = Callable[..., tuple[int, str]]

SCRIPT_PATH = "deploy/compose/postgres/provision-db.sh"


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


def test_provision_fails_when_a_password_is_missing(
    postgres: DockerContainer, provision: Provision
) -> None:
    code, stderr = provision(postgres, "-u", "HUB_DB_PASSWORD_OPS")

    assert code != 0
    assert "HUB_DB_PASSWORD_OPS" in stderr


def test_provision_script_has_unix_line_endings() -> None:
    script = Path(__file__).parents[4] / SCRIPT_PATH

    assert b"\r" not in script.read_bytes()
