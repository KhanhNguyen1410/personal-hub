"""The engine must give up on a slow query and on an exhausted pool, not wait forever."""

from collections.abc import Callable

import pytest
from sqlalchemy import text
from sqlalchemy.exc import DBAPIError
from sqlalchemy.exc import TimeoutError as PoolTimeoutError
from sqlalchemy.ext.asyncio import AsyncEngine

pytestmark = pytest.mark.integration

type ConnectWith = Callable[..., AsyncEngine]


async def test_query_longer_than_statement_timeout_is_cancelled(connect_with: ConnectWith) -> None:
    engine = connect_with(statement_timeout_ms=100)

    with pytest.raises(DBAPIError, match="statement timeout"):
        async with engine.connect() as conn:
            await conn.execute(text("SELECT pg_sleep(1)"))


async def test_borrowing_from_exhausted_pool_times_out(connect_with: ConnectWith) -> None:
    engine = connect_with(pool_size=1, max_overflow=0, pool_timeout_seconds=0.2)

    async with engine.connect():
        with pytest.raises(PoolTimeoutError):
            async with engine.connect():
                pass
