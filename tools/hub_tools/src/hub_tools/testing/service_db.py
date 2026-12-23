"""A service database at Alembic head, on the shared test Postgres."""

from pathlib import Path

from alembic import command
from alembic.config import Config
from testcontainers.core.container import DockerContainer

from hub_common.db import DatabaseSettings
from hub_tools.testing.postgres import DATABASE_NAME, PASSWORDS, POSTGRES_PORT


def service_database(service: str, postgres: DockerContainer) -> DatabaseSettings:
    """Settings that log in as `<service>_svc` to the container."""
    return DatabaseSettings.model_validate(
        {
            "host": postgres.get_container_host_ip(),
            "port": postgres.get_exposed_port(POSTGRES_PORT),
            "name": DATABASE_NAME,
            "user": f"{service}_svc",
            "password": PASSWORDS[service],
        }
    )


def migrated_service_database(
    service: str, postgres: DockerContainer, migrations_dir: Path
) -> DatabaseSettings:
    """Run `alembic upgrade head` as the service role and return its settings.

    The container is shared, so the caller wipes rows per test.
    """
    database = service_database(service, postgres)
    config = Config()
    config.set_main_option("script_location", str(migrations_dir))
    config.attributes["database"] = database
    command.upgrade(config, "head")
    return database
