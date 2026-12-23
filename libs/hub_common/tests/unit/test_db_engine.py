import asyncio
from collections.abc import AsyncIterator
from typing import Any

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


@pytest.fixture
def captured_engine_kwargs(monkeypatch: pytest.MonkeyPatch) -> dict[str, Any]:
    """Record what the factory hands to SQLAlchemy, so no private pool attribute is read."""
    captured: dict[str, Any] = {}

    def fake_create_async_engine(_url: object, **kwargs: Any) -> object:
        captured.update(kwargs)
        return object()

    monkeypatch.setattr("hub_common.db.engine.create_async_engine", fake_create_async_engine)
    return captured


def test_engine_uses_configured_max_overflow(captured_engine_kwargs: dict[str, Any]) -> None:
    create_database_engine(make_settings(max_overflow=4))

    assert captured_engine_kwargs["max_overflow"] == 4


def test_engine_checks_a_connection_before_reusing_it(
    captured_engine_kwargs: dict[str, Any],
) -> None:
    create_database_engine(make_settings())

    assert captured_engine_kwargs["pool_pre_ping"] is True


def test_engine_uses_configured_pool_timeout(captured_engine_kwargs: dict[str, Any]) -> None:
    create_database_engine(make_settings(pool_timeout_seconds=1.5))

    assert captured_engine_kwargs["pool_timeout"] == 1.5


def test_engine_sets_statement_timeout_on_server_and_client(
    captured_engine_kwargs: dict[str, Any],
) -> None:
    create_database_engine(make_settings(statement_timeout_ms=2000))

    connect_args = captured_engine_kwargs["connect_args"]
    assert connect_args["server_settings"] == {"statement_timeout": "2000"}
    # The client gives up a little later than the server, so the server's error wins.
    assert connect_args["command_timeout"] == 3.0


async def test_connecting_gives_up_after_configured_timeout(silent_server_port: int) -> None:
    settings = make_settings(port=silent_server_port, connect_timeout_seconds=0.2)
    engine = create_database_engine(settings)

    async with asyncio.timeout(2):  # fails the test quickly if the engine never gives up
        with pytest.raises(TimeoutError):
            await engine.connect().start()
    await engine.dispose()


def test_database_errors_do_not_print_bound_values() -> None:
    """SQLAlchemy adds `[parameters: ...]` to its errors, and those reach the log store."""
    engine = create_database_engine(
        DatabaseSettings.model_validate({"host": "h", "name": "n", "user": "u", "password": "p"})
    )

    assert engine.sync_engine.hide_parameters
