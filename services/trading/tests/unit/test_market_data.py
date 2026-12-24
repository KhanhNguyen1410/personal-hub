"""`PublicMarketData` against Bybit-shaped answers: keyless reads, and nothing is ever guessed."""

import asyncio
import re
from collections.abc import AsyncIterator, Callable
from dataclasses import dataclass, field
from datetime import UTC, datetime, timedelta
from decimal import Decimal
from typing import Any

import httpx
import pytest
import respx
from bybit_fixtures import load_fixture

from trading.adapters.bybit.market_data import CLOSE_GRACE, MAX_CANDLES, PublicMarketData
from trading.domain.errors import ExchangeRejected, ExchangeUnavailable
from trading.domain.market import CandleInterval

BASE = "https://market.test"
SYMBOL = "BTCUSDT"
MINUTE = timedelta(minutes=1)
# Twelve seconds into 12:00: the 11:59 candle is closed, the 12:00 one is forming.
NOW = datetime(2026, 12, 23, 12, 0, 12, tzinfo=UTC)
FORMING = NOW.replace(second=0)
PRICE = "46820.70"
BUSY_PAUSE = 0.05


def ms(moment: datetime) -> int:
    return int(moment.timestamp() * 1000)


@dataclass(slots=True)
class FakeKline:
    """Answers `/v5/market/kline` the way Bybit does: newest first, capped, forming included."""

    server_time: datetime = NOW
    missing: set[datetime] = field(default_factory=set)
    requests: list[httpx.Request] = field(default_factory=list)

    def __call__(self, request: httpx.Request) -> httpx.Response:
        self.requests.append(request)
        params = request.url.params
        length = int(params["interval"]) * 60
        newest = int(self.server_time.timestamp()) // length * length
        end = min(newest, int(params["end"]) // 1000) if "end" in params else newest
        start = int(params["start"]) // 1000 if "start" in params else 0
        rows: list[list[str]] = []
        at = end // length * length
        while at >= start and len(rows) < int(params["limit"]):
            if datetime.fromtimestamp(at, tz=UTC) not in self.missing:
                rows.append([str(at * 1000), "100.10", "101.5", "99.5", "100.75", "12.5", "1250"])
            at -= length
        body = {
            "retCode": 0,
            "retMsg": "OK",
            "result": {"list": rows},
            "time": ms(self.server_time),
        }
        return httpx.Response(200, json=body)


@pytest.fixture
def clock() -> list[datetime]:
    return [NOW]


@pytest.fixture
async def market(clock: list[datetime]) -> AsyncIterator[PublicMarketData]:
    async with httpx.AsyncClient(base_url=BASE) as http:
        yield PublicMarketData(http, now=lambda: clock[0], busy_pauses=(BUSY_PAUSE,))


@pytest.fixture
def kline(respx_mock: respx.MockRouter) -> FakeKline:
    fake = FakeKline()
    respx_mock.get(f"{BASE}/v5/market/kline").mock(side_effect=fake)
    return fake


async def test_candles_since_are_closed_minutes_oldest_first(
    market: PublicMarketData, kline: FakeKline
) -> None:
    got = await market.candles_since(SYMBOL, since=FORMING - 3 * MINUTE)

    assert [c.open_at for c in got] == [FORMING - i * MINUTE for i in (3, 2, 1)]
    assert (got[0].open, got[0].high) == (Decimal("100.10"), Decimal("101.5"))
    assert isinstance(got[0].low, Decimal)
    assert kline.requests[0].url.params["interval"] == "1"


async def test_candles_since_starts_at_the_next_whole_minute(
    market: PublicMarketData, kline: FakeKline
) -> None:
    got = await market.candles_since(SYMBOL, since=FORMING - 3 * MINUTE + timedelta(seconds=1))

    assert got[0].open_at == FORMING - 2 * MINUTE
    assert len(kline.requests) == 1


async def test_candles_since_pages_past_one_thousand_minutes(
    market: PublicMarketData, kline: FakeKline
) -> None:
    count = 2 * MAX_CANDLES + 5

    got = await market.candles_since(SYMBOL, since=FORMING - count * MINUTE)

    assert [c.open_at for c in got] == [FORMING - i * MINUTE for i in range(count, 0, -1)]
    assert len(kline.requests) == 3


async def test_candles_since_asks_nothing_when_no_minute_has_closed(
    market: PublicMarketData, kline: FakeKline
) -> None:
    assert await market.candles_since(SYMBOL, since=FORMING) == []
    assert kline.requests == []


@pytest.mark.parametrize(
    "missing", [3, 1000, 1001, 1], ids=["middle", "page-end", "next", "newest"]
)
async def test_a_missing_minute_is_an_error_and_never_filled_in(
    market: PublicMarketData, kline: FakeKline, missing: int
) -> None:
    since = FORMING - 1500 * MINUTE
    kline.missing.add(FORMING - missing * MINUTE)

    with pytest.raises(ExchangeUnavailable, match="missing"):
        await market.candles_since(SYMBOL, since=since)


async def test_a_minute_that_closed_this_instant_waits_for_its_last_trades(
    market: PublicMarketData, kline: FakeKline, clock: list[datetime]
) -> None:
    clock[0] = kline.server_time = FORMING + CLOSE_GRACE / 2

    got = await market.candles_since(SYMBOL, since=FORMING - 3 * MINUTE)

    assert [c.open_at for c in got] == [FORMING - 3 * MINUTE, FORMING - 2 * MINUTE]


async def test_a_fast_local_clock_does_not_close_the_forming_candle(
    market: PublicMarketData, kline: FakeKline, clock: list[datetime]
) -> None:
    clock[0] = NOW + MINUTE

    got = await market.candles_since(SYMBOL, since=FORMING - 2 * MINUTE)

    assert [c.open_at for c in got] == [FORMING - 2 * MINUTE, FORMING - MINUTE]
    assert kline.requests


async def test_recent_candles_end_with_the_forming_one(
    market: PublicMarketData, kline: FakeKline
) -> None:
    got = await market.recent_candles(SYMBOL, CandleInterval.H4, limit=3)

    assert [c.open_at.hour for c in got] == [4, 8, 12]
    params = kline.requests[0].url.params
    assert (params["interval"], params["limit"]) == ("240", "3")


async def test_closed_candles_leave_the_forming_quarter_out(
    market: PublicMarketData, kline: FakeKline
) -> None:
    got = await market.closed_candles(SYMBOL, limit=2)

    assert [c.open_at for c in got] == [
        FORMING - timedelta(minutes=30),
        FORMING - timedelta(minutes=15),
    ]
    assert kline.requests[0].url.params["interval"] == "15"


async def test_recorded_one_minute_candles_are_read(
    respx_mock: respx.MockRouter, clock: list[datetime], market: PublicMarketData
) -> None:
    body = load_fixture(f"kline_1m_{SYMBOL}")
    rows = body["result"]["list"]
    clock[0] = datetime.fromtimestamp(body["time"] / 1000, tz=UTC)
    oldest = datetime.fromtimestamp(int(rows[-1][0]) / 1000, tz=UTC)
    respx_mock.get(f"{BASE}/v5/market/kline").mock(return_value=httpx.Response(200, json=body))

    got = await market.candles_since(SYMBOL, since=oldest)

    assert len(got) == len(rows) - 1
    assert got[0].high == Decimal(rows[-1][2])


async def test_last_price_and_instrument_are_decimals_and_rules_are_cached(
    respx_mock: respx.MockRouter, market: PublicMarketData
) -> None:
    respx_mock.get(f"{BASE}/v5/market/tickers").mock(return_value=listing({"lastPrice": PRICE}))
    rules_route = respx_mock.get(f"{BASE}/v5/market/instruments-info").mock(
        return_value=httpx.Response(200, json=load_fixture(f"instruments_{SYMBOL}"))
    )

    assert await market.last_price(SYMBOL) == Decimal(PRICE)
    first = await market.instrument(SYMBOL)
    assert await market.instrument(SYMBOL) == first
    assert rules_route.call_count == 1


async def test_a_quote_carries_the_time_of_the_exchange(
    respx_mock: respx.MockRouter, market: PublicMarketData
) -> None:
    body = {"retCode": 0, "result": {"list": [{"lastPrice": PRICE}]}, "time": ms(NOW + MINUTE)}
    respx_mock.get(f"{BASE}/v5/market/tickers").mock(return_value=httpx.Response(200, json=body))

    quote = await market.quote(SYMBOL)

    assert (quote.price, quote.at) == (Decimal(PRICE), NOW + MINUTE)


async def test_an_unknown_instrument_is_rejected(
    respx_mock: respx.MockRouter, market: PublicMarketData
) -> None:
    respx_mock.get(f"{BASE}/v5/market/instruments-info").mock(return_value=listing())

    with pytest.raises(ExchangeRejected, match="no instrument"):
        await market.instrument("NOPE")


def listing(*rows: Any) -> httpx.Response:
    return httpx.Response(200, json={"retCode": 0, "retMsg": "OK", "result": {"list": list(rows)}})


Read = Callable[[PublicMarketData], Any]
READS: dict[str, Read] = {
    "price": lambda m: m.last_price(SYMBOL),
    "since": lambda m: m.candles_since(SYMBOL, since=FORMING - 5 * MINUTE),
    "recent": lambda m: m.recent_candles(SYMBOL, CandleInterval.M1, limit=5),
    "closed": lambda m: m.closed_candles(SYMBOL, limit=5),
    "instrument": lambda m: m.instrument(SYMBOL),
}
FAILURES: dict[str, httpx.Response | Exception] = {
    "ret-code": httpx.Response(200, json={"retCode": 10001, "retMsg": "params error"}),
    "http-403": httpx.Response(403, text="<html>blocked</html>"),
    "http-429": httpx.Response(429),
    "http-503": httpx.Response(503),
    "timeout": httpx.ReadTimeout("slow"),
    "not-json": httpx.Response(200, text="<html>"),
    "not-an-envelope": httpx.Response(200, json=[1]),
    "broken-row": listing(["not-a-time"]),
    "null-list": httpx.Response(200, json={"retCode": 0, "result": {"list": [None]}}),
}


@pytest.mark.parametrize("read", READS.values(), ids=READS)
@pytest.mark.parametrize("failure", FAILURES.values(), ids=FAILURES)
async def test_every_failure_of_the_price_source_is_exchange_unavailable(
    respx_mock: respx.MockRouter,
    market: PublicMarketData,
    read: Read,
    failure: httpx.Response | Exception,
) -> None:
    route = respx_mock.get(url__regex=re.escape(BASE))
    if isinstance(failure, Exception):
        route.mock(side_effect=failure)
    else:
        route.mock(return_value=failure)

    with pytest.raises(ExchangeUnavailable) as caught:
        await read(market)

    assert BASE not in str(caught.value)


async def test_nobody_asks_again_until_the_pause_after_a_refusal_is_over(
    respx_mock: respx.MockRouter, market: PublicMarketData
) -> None:
    asked: list[float] = []
    first = asyncio.Event()

    def answer(_: httpx.Request) -> httpx.Response:
        asked.append(asyncio.get_running_loop().time())
        if len(asked) == 1:
            first.set()
            return httpx.Response(200, json={"retCode": 10006, "retMsg": "Too many visits!"})
        return listing({"lastPrice": PRICE})

    respx_mock.get(f"{BASE}/v5/market/tickers").mock(side_effect=answer)
    refused = asyncio.create_task(market.last_price(SYMBOL))
    await first.wait()
    await asyncio.sleep(BUSY_PAUSE / 5)
    another = asyncio.create_task(market.last_price("ETHUSDT"))

    assert await refused == await another == Decimal(PRICE)
    assert min(asked[1:]) - asked[0] >= BUSY_PAUSE


async def test_only_too_many_requests_is_asked_again(
    respx_mock: respx.MockRouter, market: PublicMarketData
) -> None:
    route = respx_mock.get(f"{BASE}/v5/market/tickers").mock(return_value=httpx.Response(503))

    with pytest.raises(ExchangeUnavailable):
        await market.last_price(SYMBOL)

    assert route.call_count == 1


async def test_an_empty_ticker_list_is_unavailable(
    respx_mock: respx.MockRouter, market: PublicMarketData
) -> None:
    respx_mock.get(f"{BASE}/v5/market/tickers").mock(return_value=listing())

    with pytest.raises(ExchangeUnavailable):
        await market.last_price(SYMBOL)


async def test_every_request_is_a_keyless_market_read(
    respx_mock: respx.MockRouter, market: PublicMarketData
) -> None:
    kline = FakeKline()
    respx_mock.get(f"{BASE}/v5/market/kline").mock(side_effect=kline)
    respx_mock.get(f"{BASE}/v5/market/tickers").mock(return_value=listing({"lastPrice": PRICE}))
    respx_mock.get(f"{BASE}/v5/market/instruments-info").mock(
        return_value=httpx.Response(200, json=load_fixture(f"instruments_{SYMBOL}"))
    )
    for read in READS.values():
        await read(market)

    assert len(respx_mock.calls) == len(READS)
    for call in respx_mock.calls:
        assert call.request.method == "GET"
        assert call.request.url.path.startswith("/v5/market/")
        assert not [h for h in call.request.headers if h.lower().startswith("x-bapi")]
        assert "traceparent" not in call.request.headers
