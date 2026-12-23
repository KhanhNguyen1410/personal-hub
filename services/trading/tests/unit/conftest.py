"""Fixtures shared by the Bybit adapter unit tests."""

from collections.abc import AsyncIterator
from pathlib import Path

import pytest
from bybit_stub import write_credentials

from hub_common.testing.tracing import spans
from trading.adapters.bybit.client import BybitClient
from trading.adapters.bybit.exchange import BybitExchange
from trading.settings import TradingSettings

__all__ = ["exchange", "spans"]


@pytest.fixture
async def exchange(tmp_path: Path) -> AsyncIterator[BybitExchange]:
    client = BybitClient(TradingSettings(), write_credentials(tmp_path))
    yield BybitExchange(client, read_pause_seconds=0)
    await client.aclose()
