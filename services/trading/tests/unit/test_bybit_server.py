"""The fake exchange of the observability smoke speaks enough Bybit for the real adapter."""

import threading
from collections.abc import AsyncIterator, Iterator
from datetime import UTC, datetime, timedelta
from decimal import Decimal
from pathlib import Path

import httpx
import pytest
from bybit_fixtures import FIXTURE_DIR
from bybit_server import create_server
from bybit_stub import write_credentials

from trading.adapters.bybit.client import BybitClient
from trading.adapters.bybit.exchange import BybitExchange
from trading.domain.errors import ExchangeUnavailable, OrderOutcomeUnknown
from trading.domain.market import EntryOrder, Side
from trading.settings import TradingSettings

SYMBOL = "BTCUSDT"
BOT_PATH = "/bot123456:fake-token/sendMessage"


@pytest.fixture
def fake_url() -> Iterator[str]:
    server = create_server("127.0.0.1", 0, FIXTURE_DIR)
    thread = threading.Thread(target=server.serve_forever)
    thread.start()
    yield f"http://127.0.0.1:{server.server_address[1]}"
    server.shutdown()
    server.server_close()
    thread.join()


@pytest.fixture
async def control(fake_url: str) -> AsyncIterator[httpx.AsyncClient]:
    async with httpx.AsyncClient(base_url=fake_url) as client:
        yield client


@pytest.fixture
async def exchange(fake_url: str, tmp_path: Path) -> AsyncIterator[BybitExchange]:
    settings = TradingSettings(bybit_base_url=fake_url)
    client = BybitClient(settings, write_credentials(tmp_path))
    yield BybitExchange(client, read_pause_seconds=0)
    await client.aclose()


async def test_every_read_of_the_adapter_works_on_an_empty_account(
    exchange: BybitExchange,
) -> None:
    since = datetime.now(UTC) - timedelta(days=1)

    await exchange.ensure_one_way_mode([SYMBOL, "ETHUSDT"])
    await exchange.set_leverage(SYMBOL, 3)
    balance = await exchange.equity()

    assert balance.equity == balance.available > Decimal(0)
    assert await exchange.positions() == []
    assert await exchange.closed_candles(SYMBOL, limit=100) == []
    assert await exchange.last_price(SYMBOL) > 0
    assert (await exchange.instrument(SYMBOL)).tick_size > 0
    assert await exchange.find_order(SYMBOL, "hubtest0001") is None
    assert await exchange.closed_pnl(SYMBOL, since=since) == []
    assert await exchange.cancel_all() == 0


async def test_fail_mode_makes_the_exchange_unavailable_until_switched_back(
    exchange: BybitExchange, control: httpx.AsyncClient
) -> None:
    await control.post("/__mode", json={"mode": "fail"})
    with pytest.raises(ExchangeUnavailable):
        await exchange.positions()
    with pytest.raises(ExchangeUnavailable):
        await exchange.last_price(SYMBOL)

    await control.post("/__mode", json={"mode": "ok"})

    assert await exchange.positions() == []


async def test_entry_order_is_always_refused_and_counted(
    exchange: BybitExchange, control: httpx.AsyncClient
) -> None:
    order = EntryOrder(
        symbol=SYMBOL,
        side=Side.BUY,
        qty=Decimal("0.01"),
        stop_loss=Decimal(96500),
        take_profit=Decimal(99400),
        client_order_id="hubtest0001",
    )

    with pytest.raises(OrderOutcomeUnknown):
        await exchange.place_entry(order)

    assert (await control.get("/__calls")).json()["order_create"] == 1


async def test_telegram_messages_are_accepted_and_kept(control: httpx.AsyncClient) -> None:
    response = await control.post(BOT_PATH, json={"chat_id": "42", "text": "<b>TargetDown</b>"})

    assert response.json()["ok"] is True
    assert (await control.get("/__messages")).json() == ["<b>TargetDown</b>"]


async def test_unknown_path_is_not_found(control: httpx.AsyncClient) -> None:
    assert (await control.get("/v5/account/unknown")).status_code == 404
