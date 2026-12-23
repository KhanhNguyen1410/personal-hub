"""Bybit-specific behaviour of `BybitExchange`: request shapes, lookups, cancel contract."""

import json
from dataclasses import replace
from datetime import UTC, datetime, timedelta
from decimal import Decimal
from typing import Any

import httpx
import pytest
import respx
from bybit_stub import BASE, answer, listing, order_row, position_row

from trading.adapters.bybit.exchange import CLOSE_READ_ATTEMPTS, BybitExchange
from trading.domain.errors import (
    NO_POSITION_CODE,
    ExchangeRejected,
    ExchangeUnavailable,
    PositionModeUnsupported,
)
from trading.domain.market import EntryOrder, Side

SYMBOL = "BTCUSDT"
LINK = "hubtest0001"
ENTRY = EntryOrder(
    symbol=SYMBOL,
    side=Side.BUY,
    qty=Decimal("0.010"),
    stop_loss=Decimal("96500.00"),
    take_profit=Decimal("9.94E+4"),
    client_order_id=LINK,
)
CREATE = f"{BASE}/v5/order/create"
REALTIME = f"{BASE}/v5/order/realtime"
HISTORY = f"{BASE}/v5/order/history"
POSITIONS = f"{BASE}/v5/position/list"
CANCEL = f"{BASE}/v5/order/cancel-all"


def sent(route: respx.Route) -> dict[str, Any]:
    body: dict[str, Any] = json.loads(route.calls[-1].request.content)
    return body


@respx.mock
async def test_entry_carries_stop_loss_and_take_profit_in_the_same_request(
    exchange: BybitExchange,
) -> None:
    create = respx.post(CREATE).mock(return_value=answer({"orderId": "o1"}))
    respx.get(REALTIME).mock(return_value=listing(order_row(LINK)))

    placed = await exchange.place_entry(ENTRY)

    assert sent(create) == {
        "category": "linear",
        "symbol": SYMBOL,
        "side": "Buy",
        "orderType": "Market",
        "qty": "0.01",
        "positionIdx": 0,
        "orderLinkId": LINK,
        "tpslMode": "Full",
        "stopLoss": "96500",
        "takeProfit": "99400",
        "slTriggerBy": "MarkPrice",
        "tpTriggerBy": "MarkPrice",
    }
    assert (placed.status, placed.filled_qty, placed.avg_price) == (
        "filled",
        Decimal("0.01"),
        Decimal("97450.5"),
    )


@respx.mock
async def test_accepted_order_is_returned_even_if_the_follow_up_lookup_fails(
    exchange: BybitExchange,
) -> None:
    respx.post(CREATE).mock(return_value=answer({"orderId": "o1"}))
    respx.get(REALTIME).mock(side_effect=httpx.ReadTimeout("slow"))

    placed = await exchange.place_entry(ENTRY)

    assert (placed.status, placed.exchange_order_id) == ("new", "o1")


@respx.mock
@pytest.mark.parametrize(("held", "close_side"), [("Buy", "Sell"), ("Sell", "Buy")])
async def test_close_sends_a_reduce_only_order_for_the_whole_position(
    exchange: BybitExchange, held: str, close_side: str
) -> None:
    respx.get(POSITIONS).mock(return_value=listing(position_row(side=held)))
    create = respx.post(CREATE).mock(return_value=answer({"orderId": "o2"}))
    respx.get(REALTIME).mock(return_value=listing(order_row("hubclose0001")))

    await exchange.close_position(SYMBOL, "hubclose0001")

    assert sent(create) == {
        "category": "linear",
        "symbol": SYMBOL,
        "side": close_side,
        "orderType": "Market",
        "qty": "0",
        "positionIdx": 0,
        "orderLinkId": "hubclose0001",
        "reduceOnly": True,
        "closeOnTrigger": True,
    }


@respx.mock
async def test_close_without_a_position_sends_nothing(exchange: BybitExchange) -> None:
    flat = position_row(side="", size="0", stopLoss="", takeProfit="")
    respx.get(POSITIONS).mock(return_value=listing(flat))
    create = respx.post(CREATE).mock(return_value=answer())

    with pytest.raises(ExchangeRejected) as caught:
        await exchange.close_position(SYMBOL, "hubclose0002")

    assert caught.value.code == NO_POSITION_CODE
    assert create.call_count == 0


@respx.mock
async def test_close_retries_a_failed_position_read_before_sending(
    exchange: BybitExchange,
) -> None:
    # Nothing was sent yet: one blip on the read must not turn into a 2-minute reconcile of an
    # order that never existed (final review S2).
    respx.get(POSITIONS).mock(
        side_effect=[httpx.ReadTimeout("slow"), listing(position_row(side="Buy"))]
    )
    create = respx.post(CREATE).mock(return_value=answer({"orderId": "o2"}))
    respx.get(REALTIME).mock(return_value=listing(order_row("hubclose0004")))

    await exchange.close_position(SYMBOL, "hubclose0004")

    assert create.call_count == 1


@respx.mock
async def test_close_gives_up_after_bounded_read_failures_without_sending(
    exchange: BybitExchange,
) -> None:
    reads = respx.get(POSITIONS).mock(side_effect=httpx.ReadTimeout("slow"))
    create = respx.post(CREATE).mock(return_value=answer())

    with pytest.raises(ExchangeUnavailable):
        await exchange.close_position(SYMBOL, "hubclose0005")

    assert (reads.call_count, create.call_count) == (CLOSE_READ_ATTEMPTS, 0)


@respx.mock
async def test_position_gone_between_read_and_close_is_the_no_position_answer(
    exchange: BybitExchange,
) -> None:
    respx.get(POSITIONS).mock(return_value=listing(position_row()))
    respx.post(CREATE).mock(return_value=answer(code=110017, msg="position is zero"))

    with pytest.raises(ExchangeRejected) as caught:
        await exchange.close_position(SYMBOL, "hubclose0003")

    assert caught.value.code == NO_POSITION_CODE


@respx.mock
async def test_leverage_already_set_is_not_an_error(exchange: BybitExchange) -> None:
    route = respx.post(f"{BASE}/v5/position/set-leverage").mock(
        return_value=answer(code=110043, msg="leverage not modified")
    )

    await exchange.set_leverage(SYMBOL, 3)

    assert sent(route) == {
        "category": "linear",
        "symbol": SYMBOL,
        "buyLeverage": "3",
        "sellLeverage": "3",
    }


@respx.mock
async def test_leverage_refused_for_another_reason_is_raised(exchange: BybitExchange) -> None:
    respx.post(f"{BASE}/v5/position/set-leverage").mock(return_value=answer(code=110013))

    with pytest.raises(ExchangeRejected):
        await exchange.set_leverage(SYMBOL, 300)


@respx.mock
async def test_find_order_looks_in_history_when_realtime_has_nothing(
    exchange: BybitExchange,
) -> None:
    respx.get(REALTIME).mock(return_value=listing())
    history = respx.get(HISTORY).mock(return_value=listing(order_row(LINK)))

    found = await exchange.find_order(SYMBOL, LINK)

    assert found is not None
    assert found.status == "filled"
    assert history.calls[0].request.url.params["orderLinkId"] == LINK


@respx.mock
async def test_find_order_asks_history_for_dead_orders_explicitly(
    exchange: BybitExchange,
) -> None:
    respx.get(REALTIME).mock(return_value=listing())
    history = respx.get(HISTORY).mock(
        side_effect=[listing(), listing(order_row(LINK, "Cancelled", cumExecQty="0", avgPrice=""))]
    )

    found = await exchange.find_order(SYMBOL, LINK)

    assert found is not None
    assert (found.status, found.filled_qty, found.avg_price) == ("cancelled", Decimal(0), None)
    assert history.calls[1].request.url.params["orderStatus"] == "Cancelled,Rejected,Deactivated"


@respx.mock
async def test_find_order_returns_none_when_no_listing_has_it(exchange: BybitExchange) -> None:
    respx.get(REALTIME).mock(return_value=listing())
    respx.get(HISTORY).mock(return_value=listing(order_row("someoneelse")))

    assert await exchange.find_order(SYMBOL, LINK) is None


@respx.mock
@pytest.mark.parametrize(
    ("status", "expected"),
    [
        ("New", "new"),
        ("PartiallyFilled", "partially_filled"),
        ("PartiallyFilledCanceled", "cancelled"),
        ("Rejected", "rejected"),
    ],
)
async def test_order_statuses_are_translated(
    exchange: BybitExchange, status: str, expected: str
) -> None:
    respx.get(REALTIME).mock(return_value=listing(order_row(LINK, status)))

    found = await exchange.find_order(SYMBOL, LINK)

    assert found is not None
    assert found.status == expected


@respx.mock
async def test_an_order_status_we_do_not_know_is_not_guessed(exchange: BybitExchange) -> None:
    respx.get(REALTIME).mock(return_value=listing(order_row(LINK, "Teleported")))

    with pytest.raises(ExchangeRejected, match="Teleported"):
        await exchange.find_order(SYMBOL, LINK)


@respx.mock
async def test_cancel_all_cancels_usdt_linear_orders_and_checks_none_are_left(
    exchange: BybitExchange,
) -> None:
    cancel = respx.post(CANCEL).mock(
        return_value=answer({"list": [{"orderId": "a"}, {"orderId": "b"}], "success": "1"})
    )
    left = respx.get(REALTIME).mock(return_value=listing())

    assert await exchange.cancel_all() == 4  # two in each of the two calls
    scope = {"category": "linear", "settleCoin": "USDT"}
    assert [json.loads(c.request.content) for c in cancel.calls] == [
        {**scope, "orderFilter": "Order"},
        {**scope, "orderFilter": "StopOrder", "stopOrderType": "Stop"},
    ]
    assert left.calls[0].request.url.params["settleCoin"] == "USDT"


@respx.mock
@pytest.mark.parametrize("kind", ["StopLoss", "TakeProfit", "PartialStopLoss", "TrailingStop"])
async def test_cancel_all_is_done_while_a_position_still_has_its_own_stops(
    exchange: BybitExchange, kind: str
) -> None:
    respx.post(CANCEL).mock(return_value=answer({"list": [], "success": "1"}))
    respx.get(REALTIME).mock(return_value=listing(order_row("", "Untriggered", stopOrderType=kind)))

    assert await exchange.cancel_all() == 0


@respx.mock
async def test_cancel_all_sees_an_entry_listed_behind_a_page_of_stops(
    exchange: BybitExchange,
) -> None:
    respx.post(CANCEL).mock(return_value=answer({"list": [], "success": "1"}))
    stops = listing(order_row("", "Untriggered", stopOrderType="StopLoss"), cursor="next")

    def page(request: httpx.Request) -> httpx.Response:
        return listing(order_row("stuck", "New")) if "cursor" in request.url.params else stops

    respx.get(REALTIME).mock(side_effect=page)

    with pytest.raises(ExchangeUnavailable):
        await exchange.cancel_all()


@respx.mock
async def test_cancel_all_raises_when_the_exchange_reports_failure(
    exchange: BybitExchange,
) -> None:
    respx.post(CANCEL).mock(return_value=answer({"list": [], "success": "0"}))

    with pytest.raises(ExchangeUnavailable):
        await exchange.cancel_all()


@respx.mock
async def test_cancel_all_raises_when_orders_survive_every_pass(exchange: BybitExchange) -> None:
    cancel = respx.post(CANCEL).mock(return_value=answer({"list": [], "success": "1"}))
    respx.get(REALTIME).mock(return_value=listing(order_row("stuck", "New")))

    with pytest.raises(ExchangeUnavailable):
        await exchange.cancel_all()

    assert cancel.call_count > 1


@respx.mock
async def test_positions_skip_flat_rows_and_read_missing_stops_as_none(
    exchange: BybitExchange,
) -> None:
    respx.get(POSITIONS).mock(
        return_value=listing(
            position_row("ETHUSDT", side="", size="0"),
            position_row(side="Sell", stopLoss="0", takeProfit=""),
        )
    )

    [position] = await exchange.positions()

    assert (position.symbol, position.side, position.size) == (SYMBOL, Side.SELL, Decimal("0.01"))
    assert (position.stop_loss, position.take_profit) == (None, None)


@respx.mock
async def test_equity_reads_the_usdt_coin_not_the_usd_total(exchange: BybitExchange) -> None:
    account = {
        "totalEquity": "99999",
        "totalAvailableBalance": "9675.1",
        "coin": [{"coin": "USDT", "equity": "10001.3"}],
    }
    respx.get(f"{BASE}/v5/account/wallet-balance").mock(return_value=listing(account))

    balance = await exchange.equity()

    assert (balance.equity, balance.available) == (Decimal("10001.3"), Decimal("9675.1"))


@respx.mock
async def test_available_never_exceeds_the_usdt_equity(exchange: BybitExchange) -> None:
    account = {"totalAvailableBalance": "50000", "coin": [{"coin": "USDT", "equity": "100"}]}
    respx.get(f"{BASE}/v5/account/wallet-balance").mock(return_value=listing(account))

    balance = await exchange.equity()

    assert balance.available == Decimal(100)


@respx.mock
async def test_missing_usdt_balance_is_rejected(exchange: BybitExchange) -> None:
    account = {"totalAvailableBalance": "0", "coin": []}
    respx.get(f"{BASE}/v5/account/wallet-balance").mock(return_value=listing(account))

    with pytest.raises(ExchangeRejected):
        await exchange.equity()


def pnl_row(closed_at: datetime, order_id: str) -> dict[str, str]:
    return {
        "orderId": order_id,
        "closedSize": "0.01",
        "avgEntryPrice": "97450.5",
        "avgExitPrice": "98100.2",
        "closedPnl": "6.3889",
        "updatedTime": str(int(closed_at.timestamp() * 1000)),
    }


@respx.mock
async def test_closed_pnl_walks_seven_day_windows_and_every_page(
    exchange: BybitExchange,
) -> None:
    since = datetime.now(UTC) - timedelta(days=10)
    early, late = since + timedelta(days=1), since + timedelta(days=9)
    route = respx.get(f"{BASE}/v5/position/closed-pnl").mock(
        side_effect=[
            listing(pnl_row(since - timedelta(minutes=1), "old"), cursor="page2"),
            listing(pnl_row(early, "a")),
            listing(pnl_row(late, "b")),
        ]
    )

    pnl = await exchange.closed_pnl(SYMBOL, since=since)

    assert [p.order_id for p in pnl] == ["a", "b"]
    assert (pnl[0].pnl, pnl[0].qty, pnl[0].exit_price) == (
        Decimal("6.3889"),
        Decimal("0.01"),
        Decimal("98100.2"),
    )
    first, second, third = (c.request.url.params for c in route.calls)
    assert second["cursor"] == "page2"
    assert int(third["startTime"]) - int(first["startTime"]) == 7 * 24 * 3600 * 1000


@respx.mock
async def test_forming_candle_is_dropped_and_order_is_ascending(exchange: BybitExchange) -> None:
    def row(open_at: datetime) -> list[str]:
        return [str(int(open_at.timestamp() * 1000)), "1", "2", "0.5", "1.5", "10", "15"]

    forming = datetime.now(UTC) - timedelta(minutes=1)
    last, previous = forming - timedelta(minutes=15), forming - timedelta(minutes=30)
    respx.get(f"{BASE}/v5/market/kline").mock(
        return_value=listing(row(forming), row(last), row(previous))
    )

    candles = await exchange.closed_candles(SYMBOL, limit=3)

    assert [int(c.open_at.timestamp()) for c in candles] == [
        int(previous.timestamp()),
        int(last.timestamp()),
    ]


@respx.mock
async def test_instrument_rules_are_fetched_once_per_symbol(exchange: BybitExchange) -> None:
    item = {
        "priceFilter": {"tickSize": "0.10"},
        "lotSizeFilter": {"qtyStep": "0.001", "minOrderQty": "0.001"},
        "leverageFilter": {"maxLeverage": "100.00"},
    }
    route = respx.get(f"{BASE}/v5/market/instruments-info").mock(return_value=listing(item))

    await exchange.instrument(SYMBOL)
    rules = await exchange.instrument(SYMBOL)

    assert route.call_count == 1
    assert (rules.tick_size, rules.qty_step) == (Decimal("0.1"), Decimal("0.001"))


@respx.mock
async def test_one_way_mode_is_required_at_startup(exchange: BybitExchange) -> None:
    hedge = listing(position_row(positionIdx=1), position_row(positionIdx=2))
    respx.get(POSITIONS).mock(return_value=hedge)

    with pytest.raises(PositionModeUnsupported):
        await exchange.ensure_one_way_mode((SYMBOL,))


@respx.mock
async def test_one_way_mode_passes(exchange: BybitExchange) -> None:
    respx.get(POSITIONS).mock(return_value=listing(position_row(side="", size="0")))

    await exchange.ensure_one_way_mode((SYMBOL, "ETHUSDT"))


@respx.mock
async def test_quantity_is_sent_without_exponent_notation(exchange: BybitExchange) -> None:
    create = respx.post(CREATE).mock(return_value=answer({"orderId": "o1"}))
    respx.get(REALTIME).mock(return_value=listing(order_row(LINK)))

    await exchange.place_entry(replace(ENTRY, qty=Decimal("1E+1")))

    assert sent(create)["qty"] == "10"


@respx.mock
async def test_a_number_sent_as_json_float_is_read_as_its_exact_decimal(
    exchange: BybitExchange,
) -> None:
    respx.get(f"{BASE}/v5/market/tickers").mock(
        return_value=httpx.Response(
            200, content=b'{"retCode":0,"retMsg":"OK","result":{"list":[{"lastPrice":0.1}]}}'
        )
    )

    assert await exchange.last_price(SYMBOL) == Decimal("0.1")
