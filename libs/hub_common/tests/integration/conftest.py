"""A real Postgres in Docker, set up by the same image and script as Compose.

Nothing here skips when Docker is missing: the tests must fail then.
"""

import asyncio
import time
from collections.abc import AsyncIterator, Callable, Iterator
from pathlib import Path

import pytest
import yaml
from sqlalchemy import text
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.ext.asyncio import AsyncEngine
from testcontainers.core.container import DockerContainer

from hub_common.db import DatabaseSettings, create_database_engine

COMPOSE_DIR = Path(__file__).parents[4] / "deploy" / "compose"
SCRIPT = COMPOSE_DIR / "postgres" / "provision-db.sh"
INIT_SCRIPT = "/docker-entrypoint-initdb.d/10-provision-db.sh"
STARTUP_TIMEOUT_SECONDS = 30
PASSWORDS = {
    "core": "p@ss/w:rd'",  # the characters that break naive URL and SQL quoting
    "learning": "test_learning",
    "trading": "test_trading",
    "ops": "test_ops",
}


def compose_image() -> str:
    compose = yaml.safe_load((COMPOSE_DIR / "compose.yaml").read_text(encoding="utf-8"))
    image: str = compose["services"]["postgres"]["image"]
    return image


def postgres_container() -> DockerContainer:
    # WATCH: mount một file không tồn tại thì Docker tự tạo thư mục trùng tên trên host.
    if not SCRIPT.is_file():
        pytest.fail(f"provision script is missing: {SCRIPT}")
    container = DockerContainer(compose_image()).with_exposed_ports(5432)
    container.with_envs(
        POSTGRES_USER="postgres",
        POSTGRES_PASSWORD="test_superuser",
        POSTGRES_DB="hub",
        HUB_DB_SERVICES=" ".join(PASSWORDS),
        **{f"HUB_DB_PASSWORD_{name.upper()}": value for name, value in PASSWORDS.items()},
    )
    # WATCH: testcontainers lưu volume theo host path; mount cùng một file lần hai sẽ đè lần một.
    container.with_volume_mapping(SCRIPT, INIT_SCRIPT)
    return container


def engine_for(container: DockerContainer, service: str, password: str) -> AsyncEngine:
    settings = DatabaseSettings.model_validate(
        {
            "host": container.get_container_host_ip(),
            "port": container.get_exposed_port(5432),
            "name": "hub",
            "user": f"{service}_svc",
            "password": password,
        }
    )
    return create_database_engine(settings)


async def log_in(container: DockerContainer) -> None:
    engine = engine_for(container, "core", PASSWORDS["core"])
    try:
        async with engine.connect() as conn:
            await conn.execute(text("SELECT 1"))
    finally:
        await engine.dispose()


def wait_until_provisioned(container: DockerContainer) -> None:
    deadline = time.monotonic() + STARTUP_TIMEOUT_SECONDS
    while True:
        try:
            asyncio.run(log_in(container))
        except (OSError, SQLAlchemyError) as error:
            if time.monotonic() > deadline:
                logs = b"".join(container.get_logs()).decode(errors="replace")
                pytest.fail(f"core_svc cannot log in: {error}\n{logs[-2000:]}")
            time.sleep(0.5)
        else:
            return


def running_postgres() -> Iterator[DockerContainer]:
    with postgres_container() as container:
        wait_until_provisioned(container)
        yield container


@pytest.fixture(scope="session")
def postgres() -> Iterator[DockerContainer]:
    """One server shared by the tests that do not change roles or passwords."""
    yield from running_postgres()


@pytest.fixture
def fresh_postgres() -> Iterator[DockerContainer]:
    """A server of its own, for tests that run the provision script again."""
    yield from running_postgres()


@pytest.fixture
async def connect() -> AsyncIterator[Callable[[DockerContainer, str, str], AsyncEngine]]:
    engines: list[AsyncEngine] = []

    def open_engine(container: DockerContainer, service: str, password: str) -> AsyncEngine:
        engines.append(engine_for(container, service, password))
        return engines[-1]

    yield open_engine
    for engine in engines:
        await engine.dispose()


@pytest.fixture
def connect_as(
    postgres: DockerContainer, connect: Callable[[DockerContainer, str, str], AsyncEngine]
) -> Callable[[str], AsyncEngine]:
    return lambda service: connect(postgres, service, PASSWORDS[service])


@pytest.fixture
async def connect_with(postgres: DockerContainer) -> AsyncIterator[Callable[..., AsyncEngine]]:
    """Engine of `core_svc` on the shared server; keyword arguments override its settings."""
    engines: list[AsyncEngine] = []

    def open_engine(**overrides: object) -> AsyncEngine:
        settings = DatabaseSettings.model_validate(
            {
                "host": postgres.get_container_host_ip(),
                "port": postgres.get_exposed_port(5432),
                "name": "hub",
                "user": "core_svc",
                "password": PASSWORDS["core"],
            }
            | overrides
        )
        engines.append(create_database_engine(settings))
        return engines[-1]

    yield open_engine
    for engine in engines:
        await engine.dispose()


@pytest.fixture
def provision() -> Callable[..., tuple[int, str]]:
    """Run the script again; extra arguments go to `env` to change its variables."""

    def run(container: DockerContainer, *env_args: str) -> tuple[int, str]:
        command = ["env", *env_args, "bash", INIT_SCRIPT]
        code, (_, stderr) = container.get_wrapped_container().exec_run(command, demux=True)
        return code, (stderr or b"").decode()

    return run
