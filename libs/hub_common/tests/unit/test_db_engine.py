import asyncio
from collections.abc import AsyncIterator

import pytest
from sqlalchemy.ext.asyncio import AsyncEngine
from sqlalchemy.pool import QueuePool

from hub_common.db import DatabaseSettings, create_database_engine


def make_settings(**overrides: object) -> DatabaseSettings:
    values = {"host": "127.0.0.1", "name": "hub", "user": "core_svc", "password": "pw"}
    return DatabaseSettings.model_validate(values | overrides)


def queue_pool(engine: AsyncEngine) -> QueuePool:
    assert isinstance(engine.pool, QueuePool)
    return engine.pool


@pytest.fixture
async def silent_server_port() -> AsyncIterator[int]:
    """A server that accepts TCP connections and never answers, like a hung database."""
    release = asyncio.Event()

    async def hold(_reader: asyncio.StreamReader, writer: asyncio.StreamWriter) -> None:
        await release.wait()
        writer.close()

    async with await asyncio.start_server(hold, "127.0.0.1", 0) as server:
        yield server.sockets[0].getsockname()[1]
        release.set()


async def test_engine_uses_configured_pool_size() -> None:
    engine = create_database_engine(make_settings(pool_size=3))

    assert queue_pool(engine).size() == 3
    await engine.dispose()


async def test_engine_uses_configured_max_overflow() -> None:
    engine = create_database_engine(make_settings(max_overflow=4))

    assert queue_pool(engine)._max_overflow == 4
    await engine.dispose()


async def test_engine_checks_a_connection_before_reusing_it() -> None:
    engine = create_database_engine(make_settings())

    assert queue_pool(engine)._pre_ping is True
    await engine.dispose()


async def test_connecting_gives_up_after_configured_timeout(silent_server_port: int) -> None:
    settings = make_settings(port=silent_server_port, connect_timeout_seconds=0.2)
    engine = create_database_engine(settings)

    async with asyncio.timeout(2):  # fails the test quickly if the engine never gives up
        with pytest.raises(TimeoutError):
            await engine.connect().start()
    await engine.dispose()
