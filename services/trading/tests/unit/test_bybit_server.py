"""The fake exchange of the smokes speaks enough Bybit for the real public-data adapter."""

import threading
from collections.abc import AsyncIterator, Iterator
from datetime import UTC, datetime, timedelta
from decimal import Decimal

import httpx
import pytest
from bybit_fixtures import FIXTURE_DIR
from bybit_server import FakeServer, create_server

from trading.adapters.bybit.market_data import PublicMarketData
from trading.domain.errors import ExchangeUnavailable
from trading.domain.market import CandleInterval

SYMBOL = "BTCUSDT"
BOT_PATH = "/bot123456:fake-token/sendMessage"
MINUTE = timedelta(minutes=1)


@pytest.fixture
def server() -> Iterator[FakeServer]:
    server = create_server("127.0.0.1", 0, FIXTURE_DIR)
    thread = threading.Thread(target=server.serve_forever)
    thread.start()
    yield server
    server.shutdown()
    server.server_close()
    thread.join()


@pytest.fixture
async def control(server: FakeServer) -> AsyncIterator[httpx.AsyncClient]:
    async with httpx.AsyncClient(base_url=f"http://127.0.0.1:{server.server_address[1]}") as client:
        yield client


@pytest.fixture
def market(control: httpx.AsyncClient) -> PublicMarketData:
    return PublicMarketData(control, now=lambda: datetime.now(UTC))


async def calls(control: httpx.AsyncClient) -> dict[str, object]:
    answer: dict[str, object] = (await control.get("/__calls")).json()
    return answer


async def test_every_read_of_the_adapter_works_and_is_plain_market_data(
    market: PublicMarketData, control: httpx.AsyncClient
) -> None:
    now = datetime.now(UTC)
    price = await market.last_price(SYMBOL)

    recent = await market.recent_candles(SYMBOL, CandleInterval.M1, limit=5)
    minutes = await market.candles_since(SYMBOL, since=now - 2000 * MINUTE)

    assert price > 0
    assert await market.closed_candles(SYMBOL, limit=100) == []  # 15 m: nothing for a strategy
    assert (await market.instrument(SYMBOL)).tick_size > 0
    assert len(recent) == 5
    assert recent[-1].open_at + MINUTE > now
    assert len(minutes) >= 1998  # more than one page
    assert {(c.open, c.high, c.low, c.close) for c in minutes} == {(price,) * 4}
    assert await calls(control) == {"mode": "ok", "refused": [], "signed": 0}


async def test_a_new_price_moves_the_running_candle_and_leaves_the_past(
    market: PublicMarketData, control: httpx.AsyncClient
) -> None:
    before = await market.last_price(SYMBOL)
    response = await control.post("/__price", json={"symbol": SYMBOL, "price": "50000.5"})

    assert response.status_code == 200
    assert await market.last_price(SYMBOL) == Decimal("50000.5")
    past, running = (await market.recent_candles(SYMBOL, CandleInterval.M1, limit=2))[-2:]
    assert running.close == Decimal("50000.5")
    assert {past.high, past.low, running.open} <= {before, Decimal("50000.5")}


async def test_a_candle_is_made_of_the_prices_inside_its_minute(server: FakeServer) -> None:
    log = server.state.prices[SYMBOL]
    log.changes = [(0, Decimal(100)), (60_000, Decimal(120)), (90_000, Decimal(90))]

    assert log.candle(0)[1:5] == ["100", "100", "100", "100"]
    assert log.candle(60_000)[1:5] == ["100", "120", "90", "90"]
    assert log.candle(120_000)[1:5] == ["90", "90", "90", "90"]


async def test_fail_mode_makes_prices_unavailable_until_switched_back(
    market: PublicMarketData, control: httpx.AsyncClient
) -> None:
    await control.post("/__mode", json={"mode": "fail"})
    with pytest.raises(ExchangeUnavailable):
        await market.last_price(SYMBOL)

    await control.post("/__mode", json={"mode": "ok"})

    assert await market.last_price(SYMBOL) > 0


@pytest.mark.parametrize(
    ("method", "path"),
    [
        ("GET", "/v5/account/wallet-balance"),
        ("POST", "/v5/order/create"),
        ("POST", "/v5/market/kline"),
        ("GET", "/v5/market/unknown"),
    ],
)
async def test_anything_but_market_data_is_refused_and_remembered(
    control: httpx.AsyncClient, method: str, path: str
) -> None:
    response = await control.request(method, path)

    assert response.status_code == 404
    assert (await calls(control))["refused"] == [f"{method} {path}"]


async def test_a_signed_request_is_counted(control: httpx.AsyncClient) -> None:
    await control.get("/v5/market/tickers?symbol=BTCUSDT", headers={"X-BAPI-SIGN": "0"})

    assert (await calls(control))["signed"] == 1


async def test_telegram_messages_are_accepted_and_kept(control: httpx.AsyncClient) -> None:
    response = await control.post(BOT_PATH, json={"chat_id": "42", "text": "<b>TargetDown</b>"})

    assert response.json()["ok"] is True
    assert (await control.get("/__messages")).json() == ["<b>TargetDown</b>"]
