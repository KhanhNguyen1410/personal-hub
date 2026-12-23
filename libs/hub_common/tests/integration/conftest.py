"""A real Postgres in Docker, set up by the same image and script as Compose.

Nothing here skips when Docker is missing: the tests must fail then.
"""

from collections.abc import AsyncIterator, Callable, Iterator

import pytest
from sqlalchemy.ext.asyncio import AsyncEngine
from testcontainers.core.container import DockerContainer

from hub_common.db import DatabaseSettings, create_database_engine
from hub_common.testing.tracing import spans
from hub_tools.testing.postgres import (
    DATABASE_NAME,
    INIT_SCRIPT,
    PASSWORDS,
    POSTGRES_PORT,
    PostgresStartError,
    start_postgres,
)

__all__ = ["spans"]


def engine_for(container: DockerContainer, service: str, password: str) -> AsyncEngine:
    settings = DatabaseSettings.model_validate(
        {
            "host": container.get_container_host_ip(),
            "port": container.get_exposed_port(POSTGRES_PORT),
            "name": DATABASE_NAME,
            "user": f"{service}_svc",
            "password": password,
        }
    )
    return create_database_engine(settings)


def running_postgres() -> Iterator[DockerContainer]:
    try:
        container = start_postgres()
    except PostgresStartError as error:
        pytest.fail(str(error))
    try:
        yield container
    finally:
        container.stop()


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
                "port": postgres.get_exposed_port(POSTGRES_PORT),
                "name": DATABASE_NAME,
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
