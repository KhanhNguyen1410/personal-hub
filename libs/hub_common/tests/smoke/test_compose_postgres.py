"""The running Compose stack: needs `make up`, and fails (not skips) without it."""

from collections.abc import AsyncIterator, Callable
from pathlib import Path

import pytest
from pydantic import SecretStr
from pydantic_settings import BaseSettings, SettingsConfigDict
from sqlalchemy import text
from sqlalchemy.exc import ProgrammingError
from sqlalchemy.ext.asyncio import AsyncEngine

from hub_common.db import DatabaseSettings, create_database_engine

pytestmark = pytest.mark.smoke

type ConnectAs = Callable[[str], AsyncEngine]


class ComposeEnv(BaseSettings):
    """The values Compose itself reads from `.env`."""

    model_config = SettingsConfigDict(
        env_prefix="HUB_", env_file=Path(__file__).parents[4] / ".env", extra="ignore"
    )

    postgres_port: int
    db_name: str
    db_password_core: SecretStr
    db_password_learning: SecretStr
    db_password_trading: SecretStr
    db_password_ops: SecretStr


@pytest.fixture
async def connect_as() -> AsyncIterator[ConnectAs]:
    env = ComposeEnv()
    engines: list[AsyncEngine] = []

    def open_engine(service: str) -> AsyncEngine:
        password: SecretStr = getattr(env, f"db_password_{service}")
        settings = DatabaseSettings.model_validate(
            {
                "host": "127.0.0.1",
                "port": env.postgres_port,
                "name": env.db_name,
                "user": f"{service}_svc",
                "password": password,
            }
        )
        engines.append(create_database_engine(settings))
        return engines[-1]

    yield open_engine
    for engine in engines:
        await engine.dispose()


@pytest.mark.parametrize("service", ["core", "learning", "trading", "ops"])
async def test_service_role_logs_in_to_compose_postgres(
    connect_as: ConnectAs, service: str
) -> None:
    async with connect_as(service).connect() as conn:
        assert await conn.scalar(text("SELECT current_user")) == f"{service}_svc"


async def test_service_role_cannot_create_in_another_schema(connect_as: ConnectAs) -> None:
    # Không commit: nếu quyền bị cấu hình sai, bảng cũng được rollback.
    async with connect_as("learning").connect() as conn:
        with pytest.raises(ProgrammingError, match="permission denied"):
            await conn.execute(text("CREATE TABLE core.x (id int)"))
