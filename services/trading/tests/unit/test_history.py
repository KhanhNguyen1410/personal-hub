"""Historical candle download against recorded-style Bybit responses (no real network)."""

from datetime import UTC, datetime, timedelta
from decimal import Decimal

import httpx
import pytest
import respx

from trading.adapters.bybit.history import HistoryError, download_candles, download_instrument

BASE = "https://history.test"
START = datetime(2026, 11, 1, tzinfo=UTC)
STEP = timedelta(minutes=15)


def row(index: int) -> list[str]:
    ms = int((START + STEP * index).timestamp() * 1000)
    return [str(ms), "100.5", "101", "99.5", "100.75", "12.5", "1250"]


def ok(rows: list[list[str]]) -> httpx.Response:
    return httpx.Response(200, json={"retCode": 0, "retMsg": "OK", "result": {"list": rows}})


@respx.mock
async def test_download_pages_backwards_and_yields_oldest_first() -> None:
    route = respx.get(f"{BASE}/v5/market/kline").mock(
        side_effect=[ok([row(3), row(2)]), ok([row(1), row(0)])]
    )
    async with httpx.AsyncClient(base_url=BASE) as http:
        got = [
            c
            async for c in download_candles(
                http, symbol="BTCUSDT", start=START, end=START + STEP * 4, page_size=2
            )
        ]

    assert [c.open_at for c in got] == [START + STEP * i for i in range(4)]
    assert got[0].close == Decimal("100.75")
    assert route.call_count == 2
    first = route.calls[0].request.url.params
    assert (first["category"], first["interval"], first["limit"]) == ("linear", "15", "2")


@respx.mock
async def test_download_drops_candles_outside_range_and_unclosed_ones() -> None:
    now = START + STEP * 2 + timedelta(minutes=5)  # candle 2 opened but is not closed yet
    respx.get(f"{BASE}/v5/market/kline").mock(
        side_effect=[ok([row(3), row(2), row(1), row(0)]), ok([])]
    )
    async with httpx.AsyncClient(base_url=BASE) as http:
        got = [
            c
            async for c in download_candles(
                http, symbol="BTCUSDT", start=START, end=START + STEP * 3, now=now
            )
        ]

    assert [c.open_at for c in got] == [START, START + STEP]


@respx.mock
async def test_download_raises_on_exchange_error() -> None:
    respx.get(f"{BASE}/v5/market/kline").mock(
        return_value=httpx.Response(200, json={"retCode": 10001, "retMsg": "bad", "result": {}})
    )
    async with httpx.AsyncClient(base_url=BASE) as http:
        with pytest.raises(HistoryError, match="10001"):
            _ = [
                c
                async for c in download_candles(
                    http, symbol="BTCUSDT", start=START, end=START + STEP
                )
            ]


@respx.mock
async def test_download_instrument_parses_filters_as_decimal() -> None:
    respx.get(f"{BASE}/v5/market/instruments-info").mock(
        return_value=httpx.Response(
            200,
            json={
                "retCode": 0,
                "result": {
                    "list": [
                        {
                            "symbol": "BTCUSDT",
                            "priceFilter": {"tickSize": "0.10"},
                            "lotSizeFilter": {"qtyStep": "0.001", "minOrderQty": "0.001"},
                            "leverageFilter": {"maxLeverage": "100.00"},
                        }
                    ]
                },
            },
        )
    )
    async with httpx.AsyncClient(base_url=BASE) as http:
        rules = await download_instrument(http, symbol="BTCUSDT")

    assert (rules.tick_size, rules.qty_step, rules.min_qty, rules.max_leverage) == (
        Decimal("0.10"),
        Decimal("0.001"),
        Decimal("0.001"),
        Decimal("100.00"),
    )
