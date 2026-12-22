"""Historical candle download against recorded-style OKX responses (no real network)."""

from datetime import UTC, datetime, timedelta
from decimal import Decimal
from pathlib import Path

import httpx
import pytest
import respx

from trading.adapters.okx.history import (
    CandleQuery,
    HistoryError,
    download_candles,
    download_instrument,
)

BASE = "https://history.test"
SYMBOL = "BTC-USDT-SWAP"
START = datetime(2026, 11, 1, tzinfo=UTC)
STEP = timedelta(minutes=15)
SRC = Path(__file__).parent.parent.parent / "src"


def row(index: int, confirm: str = "1") -> list[str]:
    ms = int((START + STEP * index).timestamp() * 1000)
    return [str(ms), "100.5", "101", "99.5", "100.75", "12.5", "1250", "125000", confirm]


def ok(rows: list[list[str]]) -> httpx.Response:
    return httpx.Response(200, json={"code": "0", "msg": "", "data": rows})


async def collect(http: httpx.AsyncClient, query: CandleQuery) -> list[datetime]:
    return [c.open_at async for c in download_candles(http, query)]


@respx.mock
async def test_download_pages_backwards_without_gap_or_duplicate() -> None:
    route = respx.get(f"{BASE}/api/v5/market/history-candles").mock(
        side_effect=[ok([row(3), row(2)]), ok([row(1), row(0)]), ok([])]
    )
    async with httpx.AsyncClient(base_url=BASE) as http:
        query = CandleQuery(symbol=SYMBOL, start=START, end=START + STEP * 4, page_size=2)
        got = [c async for c in download_candles(http, query)]

    assert [c.open_at for c in got] == [START + STEP * i for i in range(4)]
    assert got[0].close == Decimal("100.75")
    assert got[0].volume == Decimal("12.5")
    first = route.calls[0].request.url.params
    assert (first["instId"], first["bar"], first["limit"]) == (SYMBOL, "15m", "2")
    assert first["after"] == str(int((START + STEP * 4).timestamp() * 1000))
    second = route.calls[1].request.url.params
    assert second["after"] == str(int((START + STEP * 2).timestamp() * 1000))


@respx.mock
async def test_download_drops_unconfirmed_and_out_of_range_candles() -> None:
    respx.get(f"{BASE}/api/v5/market/history-candles").mock(
        side_effect=[ok([row(3), row(2, confirm="0"), row(1), row(0)]), ok([])]
    )
    async with httpx.AsyncClient(base_url=BASE) as http:
        got = await collect(http, CandleQuery(symbol=SYMBOL, start=START, end=START + STEP * 3))

    assert got == [START, START + STEP]


@respx.mock
async def test_download_raises_on_exchange_error() -> None:
    respx.get(f"{BASE}/api/v5/market/history-candles").mock(
        return_value=httpx.Response(200, json={"code": "50011", "msg": "rate", "data": []})
    )
    async with httpx.AsyncClient(base_url=BASE) as http:
        with pytest.raises(HistoryError, match="50011"):
            await collect(http, CandleQuery(symbol=SYMBOL, start=START, end=START + STEP))


@respx.mock
async def test_download_instrument_converts_contracts_to_coin() -> None:
    route = respx.get(f"{BASE}/api/v5/public/instruments").mock(
        return_value=httpx.Response(
            200,
            json={
                "code": "0",
                "msg": "",
                "data": [
                    {
                        "instId": SYMBOL,
                        "ctVal": "0.01",
                        "lotSz": "0.01",
                        "minSz": "0.01",
                        "tickSz": "0.1",
                        "lever": "100",
                    }
                ],
            },
        )
    )
    async with httpx.AsyncClient(base_url=BASE) as http:
        rules = await download_instrument(http, symbol=SYMBOL)

    assert dict(route.calls[0].request.url.params) == {"instType": "SWAP", "instId": SYMBOL}
    assert (rules.tick_size, rules.qty_step, rules.min_qty, rules.max_leverage) == (
        Decimal("0.1"),
        Decimal("0.0001"),
        Decimal("0.0001"),
        Decimal(100),
    )


@respx.mock
async def test_download_instrument_converts_a_tenth_coin_contract() -> None:
    respx.get(f"{BASE}/api/v5/public/instruments").mock(
        return_value=httpx.Response(
            200,
            json={
                "code": "0",
                "msg": "",
                "data": [
                    {
                        "instId": "ETH-USDT-SWAP",
                        "ctVal": "0.1",
                        "lotSz": "1",
                        "minSz": "1",
                        "tickSz": "0.01",
                        "lever": "100",
                    }
                ],
            },
        )
    )
    async with httpx.AsyncClient(base_url=BASE) as http:
        rules = await download_instrument(http, symbol="ETH-USDT-SWAP")

    assert (rules.qty_step, rules.min_qty, rules.tick_size) == (
        Decimal("0.1"),
        Decimal("0.1"),
        Decimal("0.01"),
    )


@respx.mock
@pytest.mark.parametrize(
    "failure",
    [httpx.ReadTimeout("slow"), httpx.ConnectError("down"), httpx.Response(503)],
    ids=["timeout", "connect", "http-503"],
)
async def test_download_wraps_transport_errors_in_history_error(
    failure: Exception | httpx.Response,
) -> None:
    route = respx.get(f"{BASE}/api/v5/market/history-candles")
    if isinstance(failure, httpx.Response):
        route.mock(return_value=failure)
    else:
        route.mock(side_effect=failure)

    async with httpx.AsyncClient(base_url=BASE) as http:
        with pytest.raises(HistoryError) as caught:
            await collect(http, CandleQuery(symbol=SYMBOL, start=START, end=START + STEP))

    assert isinstance(caught.value.__cause__, httpx.HTTPError)


def test_no_bybit_left_in_src() -> None:
    hits = [p for p in SRC.rglob("*.py") if "bybit" in p.read_text(encoding="utf-8").lower()]

    assert hits == []
