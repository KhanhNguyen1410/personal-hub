"""Historical candle download against Bybit-shaped responses (no real network)."""

from datetime import UTC, datetime, timedelta
from decimal import Decimal

import httpx
import pytest
import respx

from trading.adapters.bybit.history import (
    CandleQuery,
    HistoryError,
    download_candles,
    download_instrument,
)

BASE = "https://history.test"
SYMBOL = "BTCUSDT"
START = datetime(2026, 11, 1, tzinfo=UTC)
STEP = timedelta(minutes=15)


def ms(moment: datetime) -> str:
    return str(int(moment.timestamp() * 1000))


def row(index: int) -> list[str]:
    return [ms(START + STEP * index), "100.5", "101", "99.5", "100.75", "12.5", "1250"]


def ok(rows: list[object]) -> httpx.Response:
    return httpx.Response(200, json={"retCode": 0, "retMsg": "OK", "result": {"list": rows}})


async def collect(http: httpx.AsyncClient, query: CandleQuery) -> list[datetime]:
    return [c.open_at async for c in download_candles(http, query)]


@respx.mock
async def test_download_pages_backwards_without_gap_or_duplicate() -> None:
    route = respx.get(f"{BASE}/v5/market/kline").mock(
        side_effect=[ok([row(3), row(2)]), ok([row(1), row(0)]), ok([])]
    )
    async with httpx.AsyncClient(base_url=BASE) as http:
        query = CandleQuery(symbol=SYMBOL, start=START, end=START + STEP * 4, page_size=2)
        got = [c async for c in download_candles(http, query)]

    assert [c.open_at for c in got] == [START + STEP * i for i in range(4)]
    assert (got[0].close, got[0].volume) == (Decimal("100.75"), Decimal("12.5"))
    first = route.calls[0].request.url.params
    assert (first["category"], first["symbol"], first["interval"]) == ("linear", SYMBOL, "15")
    assert int(first["end"]) == int(ms(START + STEP * 4)) - 1
    assert int(route.calls[1].request.url.params["end"]) == int(ms(START + STEP * 2)) - 1


@respx.mock
async def test_download_drops_the_forming_and_out_of_range_candles() -> None:
    forming = datetime.now(UTC) - timedelta(minutes=1)
    closed = forming - STEP * 2
    live = [ms(forming), "1", "1", "1", "1", "1", "1"]
    done = [ms(closed), "1", "1", "1", "1", "1", "1"]
    old = [ms(closed - STEP * 100), "1", "1", "1", "1", "1", "1"]
    respx.get(f"{BASE}/v5/market/kline").mock(side_effect=[ok([live, done, old]), ok([])])
    async with httpx.AsyncClient(base_url=BASE) as http:
        query = CandleQuery(symbol=SYMBOL, start=closed - STEP, end=forming + STEP)
        got = await collect(http, query)

    assert [int(t.timestamp()) for t in got] == [int(closed.timestamp())]


@respx.mock
async def test_download_raises_on_exchange_error() -> None:
    respx.get(f"{BASE}/v5/market/kline").mock(
        return_value=httpx.Response(200, json={"retCode": 10006, "retMsg": "rate", "result": {}})
    )
    async with httpx.AsyncClient(base_url=BASE) as http:
        with pytest.raises(HistoryError, match="10006"):
            await collect(http, CandleQuery(symbol=SYMBOL, start=START, end=START + STEP))


@respx.mock
async def test_download_instrument_reads_coin_sized_rules() -> None:
    item = {
        "priceFilter": {"tickSize": "0.10"},
        "lotSizeFilter": {"qtyStep": "0.001", "minOrderQty": "0.001"},
        "leverageFilter": {"maxLeverage": "100.00"},
    }
    route = respx.get(f"{BASE}/v5/market/instruments-info").mock(return_value=ok([item]))
    async with httpx.AsyncClient(base_url=BASE) as http:
        rules = await download_instrument(http, symbol=SYMBOL)

    assert dict(route.calls[0].request.url.params) == {"category": "linear", "symbol": SYMBOL}
    assert (rules.tick_size, rules.qty_step, rules.min_qty, rules.max_leverage) == (
        Decimal("0.1"),
        Decimal("0.001"),
        Decimal("0.001"),
        Decimal(100),
    )


@respx.mock
async def test_download_instrument_without_a_row_raises() -> None:
    respx.get(f"{BASE}/v5/market/instruments-info").mock(return_value=ok([]))
    async with httpx.AsyncClient(base_url=BASE) as http:
        with pytest.raises(HistoryError, match="no instrument"):
            await download_instrument(http, symbol=SYMBOL)


@respx.mock
@pytest.mark.parametrize(
    "failure",
    [httpx.ReadTimeout("slow"), httpx.ConnectError("down"), httpx.Response(503)],
    ids=["timeout", "connect", "http-503"],
)
async def test_download_wraps_transport_errors_in_history_error(
    failure: Exception | httpx.Response,
) -> None:
    route = respx.get(f"{BASE}/v5/market/kline")
    if isinstance(failure, httpx.Response):
        route.mock(return_value=failure)
    else:
        route.mock(side_effect=failure)

    async with httpx.AsyncClient(base_url=BASE) as http:
        with pytest.raises(HistoryError) as caught:
            await collect(http, CandleQuery(symbol=SYMBOL, start=START, end=START + STEP))

    assert isinstance(caught.value.__cause__, httpx.HTTPError)
