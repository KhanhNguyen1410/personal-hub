"""The real price adapter under the paper account while Bybit answers "Too many visits" (10006)."""

from collections.abc import AsyncIterator, Callable
from dataclasses import dataclass, field, replace
from datetime import UTC, datetime, timedelta
from decimal import Decimal

import httpx
import pytest
from paper_world import (
    BTC,
    EQUITY,
    ETH,
    LONG,
    LONG_STOP_PNL,
    MINUTE,
    OPENED,
    SHORT,
    PaperWorld,
    minute_after,
)
from sqlalchemy.ext.asyncio import AsyncEngine

from trading.adapters.bybit.market_data import PublicMarketData
from trading.application.paper import UNAVAILABLE_CODE, PaperExchange, check_prices
from trading.domain.errors import ExchangeRejected, ExchangeUnavailable

pytestmark = pytest.mark.integration

BUSY = {"retCode": 10006, "retMsg": "Too many visits!", "result": {}}


@dataclass
class Bybit:
    """`/v5/market/*` at a flat 100, except for the minutes in `lows`."""

    now: Callable[[], datetime]
    busy: int = 0  # how many of the next answers are 10006
    lows: dict[datetime, str] = field(default_factory=dict)
    asked: list[str] = field(default_factory=list)

    def __call__(self, request: httpx.Request) -> httpx.Response:
        self.asked.append(request.url.path)
        if self.busy:
            self.busy -= 1
            return httpx.Response(200, json=BUSY)
        params = request.url.params
        rows: list[object] = [{"lastPrice": "100"}]
        if request.url.path.endswith("/kline"):
            rows = self._minutes(int(params["start"]), int(params["end"]))
        stamp = str(int(self.now().timestamp() * 1000))
        return httpx.Response(200, json={"retCode": 0, "result": {"list": rows}, "time": stamp})

    def _minutes(self, start: int, end: int) -> list[object]:
        at = datetime.fromtimestamp(start / 1000, tz=UTC)
        rows: list[object] = []
        while at <= self.now() and at.timestamp() * 1000 <= end:
            low = self.lows.get(at, "100")
            rows.append([str(int(at.timestamp() * 1000)), "100", "100", low, "100", "1", "100"])
            at += MINUTE
        return rows[::-1]


@pytest.fixture
def world(engine: AsyncEngine) -> PaperWorld:
    return PaperWorld(engine)


@pytest.fixture
def bybit(world: PaperWorld) -> Bybit:
    return Bybit(now=lambda: world.now)


@pytest.fixture
async def market(world: PaperWorld, bybit: Bybit) -> AsyncIterator[PublicMarketData]:
    transport = httpx.MockTransport(bybit)
    async with httpx.AsyncClient(base_url="https://market.test", transport=transport) as http:
        yield PublicMarketData(http, now=lambda: world.now, busy_pauses=(0.0, 0.0))


@pytest.fixture
def exchange(world: PaperWorld, market: PublicMarketData) -> PaperExchange:
    return replace(world.exchange(), market=market)


async def test_a_stop_touched_while_the_source_was_busy_is_found_once_it_answers(
    world: PaperWorld, bybit: Bybit, exchange: PaperExchange
) -> None:
    await exchange.place_entry(LONG)
    bybit.lows[minute_after(2)] = "90"
    world.now = minute_after(10) + timedelta(seconds=5)
    bybit.busy = 1000

    with pytest.raises(ExchangeUnavailable, match="10006"):
        await exchange.positions()
    assert await exchange.held_symbols() == {BTC}  # nothing closed on a guess

    bybit.busy = 0
    assert await exchange.positions() == []
    [booked] = await exchange.closed_pnl(BTC, since=OPENED)
    assert (booked.closed_at, booked.pnl) == (minute_after(3), LONG_STOP_PNL)
    assert (await exchange.equity()).equity == EQUITY + LONG_STOP_PNL


async def test_a_short_burst_of_refusals_does_not_reach_the_caller(
    bybit: Bybit, exchange: PaperExchange
) -> None:
    bybit.busy = 2

    assert (await exchange.place_entry(LONG)).status == "filled"


async def test_an_entry_while_the_source_stays_busy_is_refused_and_leaves_no_position(
    bybit: Bybit, exchange: PaperExchange
) -> None:
    bybit.busy = 1000

    with pytest.raises(ExchangeRejected) as refused:
        await exchange.place_entry(LONG)

    assert refused.value.code == UNAVAILABLE_CODE
    assert await exchange.held_symbols() == set()


async def test_a_worker_that_starts_while_the_source_is_busy_waits_for_it(
    bybit: Bybit, market: PublicMarketData
) -> None:
    bybit.busy = 7  # longer than the adapter itself waits

    await check_prices(market, [BTC, ETH], pause_seconds=0)

    assert bybit.busy == 0


async def test_a_worker_does_not_wait_for_ever_or_for_another_failure(
    bybit: Bybit, market: PublicMarketData
) -> None:
    bybit.busy = 1000

    with pytest.raises(ExchangeUnavailable):
        await check_prices(market, [BTC], pause_seconds=0)


async def test_one_minute_with_two_positions_costs_six_requests(
    world: PaperWorld, bybit: Bybit, exchange: PaperExchange
) -> None:
    await exchange.place_entry(LONG)
    await exchange.place_entry(SHORT)
    world.now = minute_after(2) + timedelta(seconds=5)
    bybit.asked.clear()

    await replace(world.sync(), exchange=exchange)()

    # Bybit allows 600 in 5 seconds per address: the worker is far from it.
    assert sorted(bybit.asked) == ["/v5/market/kline"] * 2 + ["/v5/market/tickers"] * 4
    assert (await exchange.equity()).available < Decimal(EQUITY)
