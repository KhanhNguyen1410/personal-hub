"""The two adapters under one contract: `FakeExchange` and `OkxExchange` replaying fixtures."""

from collections.abc import AsyncIterator
from datetime import UTC, datetime, timedelta
from decimal import Decimal
from pathlib import Path

import pytest
import respx
from contract_harness import Harness
from fake_exchange import FakeExchange
from okx_fixtures import load_fixture
from okx_replay import ENTRY, SYMBOL, replay_router, write_credentials

from trading.adapters.okx.client import OkxClient
from trading.adapters.okx.exchange import OkxExchange
from trading.domain.errors import ExchangeRejected
from trading.domain.market import Candle
from trading.settings import TradingSettings

REJECT_CODE = "51008"
MS = 1000


def _fake() -> Harness:
    fake = FakeExchange()
    start = datetime(2026, 12, 1, tzinfo=UTC)
    step = timedelta(minutes=15)
    candles = [
        Candle(
            symbol=SYMBOL,
            open_at=start + step * i,
            open=Decimal(100),
            high=Decimal(101),
            low=Decimal(99),
            close=Decimal(100),
            volume=Decimal(1),
        )
        for i in range(6)
    ]
    fake.seed_candles(SYMBOL, closed=candles[:5], open_candle=candles[5])
    fake.set_price(SYMBOL, Decimal("97450.5"))

    def reject() -> str:
        fake.fail_next_place(with_=ExchangeRejected, code=REJECT_CODE)
        return REJECT_CODE

    return Harness(
        exchange=fake,
        entry=ENTRY,
        open_candle_at=candles[5].open_at,
        reject_next_order=reject,
    )


def _open_candle_of_fixture() -> datetime | None:
    for row in load_fixture(f"candles_{SYMBOL}")["data"]:
        if row[8] == "0":
            return datetime.fromtimestamp(int(row[0]) / MS, tz=UTC)
    return None


@pytest.fixture(params=["fake", "okx"])
async def harness(request: pytest.FixtureRequest, tmp_path: Path) -> AsyncIterator[Harness]:
    if request.param == "fake":
        yield _fake()
        return
    client = OkxClient(TradingSettings(), write_credentials(tmp_path))
    with respx.mock(assert_all_called=False) as router:
        replay = replay_router(router)

        def reject() -> str:
            replay.reject_next_with = "order_error_insufficient_margin"
            return REJECT_CODE

        yield Harness(
            exchange=OkxExchange(client),
            entry=ENTRY,
            open_candle_at=_open_candle_of_fixture(),
            reject_next_order=reject,
        )
    await client.aclose()
