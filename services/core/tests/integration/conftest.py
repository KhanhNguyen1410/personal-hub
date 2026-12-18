"""A migrated-or-empty `core` database on a real Postgres."""

from collections.abc import Iterator

import pytest
from testcontainers.core.container import DockerContainer

from hub_common.db import DatabaseSettings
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
