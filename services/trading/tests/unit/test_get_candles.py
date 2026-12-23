"""`GetCandles`: a short shared cache in front of the public feed, for the watched pairs only."""

import asyncio
from dataclasses import dataclass, field
from datetime import UTC, datetime
from decimal import Decimal

import pytest

from trading.application.candles import FRESH_SECONDS, CandleQuery, GetCandles
from trading.domain.errors import ExchangeUnavailable, SymbolNotWatched
from trading.domain.market import Candle, CandleInterval

QUERY = CandleQuery(symbol="BTCUSDT", interval=CandleInterval.M1, limit=300)
PRICE = Decimal(100)
CANDLE = Candle(
    symbol="BTCUSDT",
    open_at=datetime(2026, 12, 23, 12, tzinfo=UTC),
    open=PRICE,
    high=PRICE,
    low=PRICE,
    close=PRICE,
    volume=PRICE,
)


@dataclass
class SlowMarket:
    """Answers when `answer` is set, and counts what it was asked."""

    asked: list[tuple[str, CandleInterval, int]] = field(default_factory=list)
    answer: asyncio.Event = field(default_factory=asyncio.Event)
    down: bool = False

    async def recent_candles(
        self, symbol: str, interval: CandleInterval, *, limit: int
    ) -> list[Candle]:
        self.asked.append((symbol, interval, limit))
        await self.answer.wait()
        if self.down:
            message = "GET /v5/market/kline failed"
            raise ExchangeUnavailable(message)
        return [CANDLE]

    async def candles_since(self, symbol: str, *, since: datetime) -> list[Candle]:
        raise AssertionError((symbol, since))


@dataclass
class Ticks:
    now: float = 0.0

    def __call__(self) -> float:
        return self.now


@pytest.fixture
def market() -> SlowMarket:
    market = SlowMarket()
    market.answer.set()
    return market


@pytest.fixture
def ticks() -> Ticks:
    return Ticks()


@pytest.fixture
def get_candles(market: SlowMarket, ticks: Ticks) -> GetCandles:
    return GetCandles(market=market, symbols=("BTCUSDT", "ETHUSDT"), clock=ticks)


async def test_an_equal_query_within_the_window_is_answered_from_memory(
    get_candles: GetCandles, market: SlowMarket, ticks: Ticks
) -> None:
    await get_candles(QUERY)
    ticks.now += FRESH_SECONDS - 0.1

    assert await get_candles(QUERY) == [CANDLE]

    assert market.asked == [("BTCUSDT", CandleInterval.M1, 300)]


async def test_an_old_answer_is_asked_again_and_forgotten(
    get_candles: GetCandles, market: SlowMarket, ticks: Ticks
) -> None:
    for limit in range(1, 6):
        await get_candles(CandleQuery(symbol="BTCUSDT", interval=CandleInterval.M1, limit=limit))
    ticks.now += FRESH_SECONDS

    await get_candles(QUERY)
    await get_candles(QUERY)

    assert len(market.asked) == 6
    assert list(get_candles._fresh) == [QUERY]


async def test_different_queries_do_not_share_an_answer(
    get_candles: GetCandles, market: SlowMarket
) -> None:
    await get_candles(QUERY)
    await get_candles(CandleQuery(symbol="ETHUSDT", interval=CandleInterval.M1, limit=300))
    await get_candles(CandleQuery(symbol="BTCUSDT", interval=CandleInterval.H1, limit=300))

    assert len(market.asked) == 3


async def test_queries_at_the_same_time_share_one_call(
    get_candles: GetCandles, market: SlowMarket
) -> None:
    market.answer.clear()
    waiting = [asyncio.create_task(get_candles(QUERY)) for _ in range(5)]
    await asyncio.sleep(0)
    market.answer.set()

    assert await asyncio.gather(*waiting) == [[CANDLE]] * 5

    assert len(market.asked) == 1


async def test_a_caller_that_leaves_does_not_take_the_answer_from_the_others(
    get_candles: GetCandles, market: SlowMarket
) -> None:
    market.answer.clear()
    first, second = (asyncio.create_task(get_candles(QUERY)) for _ in range(2))
    await asyncio.sleep(0)
    first.cancel()
    await asyncio.sleep(0)
    market.answer.set()

    assert await second == [CANDLE]

    assert first.cancelled()
    assert len(market.asked) == 1


async def test_a_failure_is_not_kept(get_candles: GetCandles, market: SlowMarket) -> None:
    market.down = True
    with pytest.raises(ExchangeUnavailable):
        await get_candles(QUERY)
    market.down = False

    assert await get_candles(QUERY) == [CANDLE]


async def test_a_pair_that_is_not_watched_never_reaches_the_exchange(
    get_candles: GetCandles, market: SlowMarket
) -> None:
    with pytest.raises(SymbolNotWatched):
        await get_candles(CandleQuery(symbol="DOGEUSDT", interval=CandleInterval.M1, limit=1))

    assert market.asked == []
