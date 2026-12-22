"""Fixtures shared by the OKX adapter unit tests."""

from collections.abc import AsyncIterator
from pathlib import Path

import pytest
from okx_replay import write_credentials

from trading.adapters.okx.client import OkxClient
from trading.adapters.okx.exchange import OkxExchange
from trading.settings import TradingSettings


@pytest.fixture
async def exchange(tmp_path: Path) -> AsyncIterator[OkxExchange]:
    client = OkxClient(TradingSettings(), write_credentials(tmp_path))
    yield OkxExchange(client)
    await client.aclose()
