"""The two adapters under one contract: `FakeExchange` and `BybitExchange` on a replayed testnet."""

from collections.abc import AsyncIterator
from datetime import UTC, datetime, timedelta
from decimal import Decimal
from pathlib import Path

import pytest
import respx
from bybit_replay import ENTRY, SYMBOL, forming_candle_at, replay_clock, replay_router
from bybit_stub import write_credentials
from contract_harness import Harness
from fake_exchange import FakeExchange

from trading.adapters.bybit.client import BybitClient
from trading.adapters.bybit.exchange import BybitExchange
from trading.domain.errors import ExchangeRejected
from trading.domain.market import Candle
from trading.settings import TradingSettings

REJECT_CODE = "110007"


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


@pytest.fixture(params=["fake", "bybit"])
async def harness(request: pytest.FixtureRequest, tmp_path: Path) -> AsyncIterator[Harness]:
    if request.param == "fake":
        yield _fake()
        return
    client = BybitClient(TradingSettings(), write_credentials(tmp_path))
    with respx.mock(assert_all_called=False) as router:
        replay = replay_router(router)

        def reject() -> str:
            replay.reject_next_with = int(REJECT_CODE)
            return REJECT_CODE

        yield Harness(
            exchange=BybitExchange(client, now=replay_clock),
            entry=ENTRY,
            open_candle_at=forming_candle_at(),
            reject_next_order=reject,
        )
    await client.aclose()
