"""OKX-specific behaviour of `OkxExchange`: unit conversion, pagination of facts, fallbacks."""

import json
from dataclasses import replace
from datetime import UTC, datetime
from decimal import Decimal
from typing import Any

import httpx
import pytest
import respx
from okx_fixtures import load_fixture
from okx_replay import BASE, ENTRY, SYMBOL, replay_router

from trading.adapters.okx.exchange import OkxExchange
from trading.domain.errors import ExchangeRejected, ExchangeUnavailable, PositionModeUnsupported
from trading.domain.market import Side

ETH = "ETH-USDT-SWAP"


def ok(data: list[dict[str, Any]]) -> httpx.Response:
    return httpx.Response(200, json={"code": "0", "msg": "", "data": data})


def instrument_row(symbol: str, ct_val: str, lot: str, min_sz: str) -> dict[str, str]:
    return {
        "instId": symbol,
        "ctVal": ct_val,
        "lotSz": lot,
        "minSz": min_sz,
        "tickSz": "0.01",
        "lever": "100",
    }


@respx.mock
async def test_order_size_is_contracts_not_coin_for_a_tenth_coin_contract(
    exchange: OkxExchange,
) -> None:
    replay_router(respx.mock)
    respx.get(f"{BASE}/api/v5/public/instruments").mock(
        return_value=ok([instrument_row(ETH, "0.1", "1", "1")])
    )
    sent: list[dict[str, Any]] = []

    def capture(request: httpx.Request) -> httpx.Response:
        sent.append(json.loads(request.content))
        return httpx.Response(200, json=load_fixture("order_place"))

    respx.post(f"{BASE}/api/v5/trade/order").mock(side_effect=capture)

    await exchange.place_entry(replace(ENTRY, symbol=ETH, qty=Decimal("0.5")))

    assert sent[0]["sz"] == "5"
    assert sent[0]["instId"] == ETH


@respx.mock
async def test_instrument_rules_are_in_coin_for_a_tenth_coin_contract(
    exchange: OkxExchange,
) -> None:
    respx.get(f"{BASE}/api/v5/public/instruments").mock(
        return_value=ok([instrument_row(ETH, "0.1", "1", "1")])
    )

    rules = await exchange.instrument(ETH)

    assert (rules.qty_step, rules.min_qty) == (Decimal("0.1"), Decimal("0.1"))


@respx.mock
async def test_instrument_is_fetched_once_per_symbol(exchange: OkxExchange) -> None:
    route = respx.get(f"{BASE}/api/v5/public/instruments").mock(
        return_value=ok([instrument_row(ETH, "0.1", "1", "1")])
    )

    await exchange.instrument(ETH)
    await exchange.instrument(ETH)

    assert route.call_count == 1


@respx.mock
async def test_unconfirmed_candle_is_dropped_and_order_is_ascending(exchange: OkxExchange) -> None:
    def row(ms: int, confirm: str) -> list[str]:
        return [str(ms), "1", "2", "0.5", "1.5", "10", "0", "0", confirm]

    rows = [row(3000, "0"), row(2000, "1"), row(1000, "1")]
    respx.get(f"{BASE}/api/v5/market/candles").mock(
        return_value=httpx.Response(200, json={"code": "0", "msg": "", "data": rows})
    )

    candles = await exchange.closed_candles(SYMBOL, limit=3)

    assert [c.open_at.timestamp() for c in candles] == [1.0, 2.0]


@respx.mock
async def test_find_order_falls_back_to_history_when_direct_lookup_misses(
    exchange: OkxExchange,
) -> None:
    replay_router(respx.mock)
    respx.get(f"{BASE}/api/v5/trade/order").mock(
        return_value=httpx.Response(200, json=load_fixture("order_get_missing"))
    )
    respx.get(f"{BASE}/api/v5/trade/orders-history").mock(
        return_value=httpx.Response(200, json=load_fixture("orders_history"))
    )

    found = await exchange.find_order(SYMBOL, "hubtest0001")

    assert found is not None
    assert (found.status, found.filled_qty, found.avg_price) == (
        "filled",
        Decimal("0.01"),
        Decimal("97450.5"),
    )


@respx.mock
async def test_find_order_returns_none_when_history_has_no_match(exchange: OkxExchange) -> None:
    replay_router(respx.mock)
    respx.get(f"{BASE}/api/v5/trade/order").mock(
        return_value=httpx.Response(200, json=load_fixture("order_get_missing"))
    )
    respx.get(f"{BASE}/api/v5/trade/orders-history").mock(
        return_value=httpx.Response(200, json=load_fixture("orders_history"))
    )

    assert await exchange.find_order(SYMBOL, "nosuchorder1") is None


@respx.mock
async def test_accepted_order_is_returned_even_if_the_follow_up_lookup_fails(
    exchange: OkxExchange,
) -> None:
    replay_router(respx.mock)
    respx.get(f"{BASE}/api/v5/trade/order").mock(side_effect=httpx.ReadTimeout("slow"))

    placed = await exchange.place_entry(ENTRY)

    assert (placed.status, placed.exchange_order_id) == ("new", "2412345678901234567")


@respx.mock
async def test_place_entry_sends_stop_loss_and_take_profit_in_the_same_request(
    exchange: OkxExchange,
) -> None:
    replay_router(respx.mock)

    await exchange.place_entry(ENTRY)

    request = next(
        c.request
        for c in respx.calls
        if c.request.url.path.endswith("trade/order") and c.request.method == "POST"
    )
    body = json.loads(request.content)
    assert body["attachAlgoOrds"] == [
        {
            "slTriggerPx": "96500",
            "slOrdPx": "-1",
            "slTriggerPxType": "mark",
            "tpTriggerPx": "99400",
            "tpOrdPx": "-1",
            "tpTriggerPxType": "mark",
        }
    ]
    assert (body["tdMode"], body["ordType"], body["side"], body["clOrdId"]) == (
        "cross",
        "market",
        "buy",
        "hubtest0001",
    )


@respx.mock
async def test_short_position_has_sell_side_and_coin_size(exchange: OkxExchange) -> None:
    replay_router(respx.mock)
    short = load_fixture("positions_open")
    short["data"][0]["pos"] = "-3"
    respx.get(f"{BASE}/api/v5/account/positions").mock(return_value=httpx.Response(200, json=short))

    [position] = await exchange.positions()

    assert (position.side, position.size) == (Side.SELL, Decimal("0.03"))


@respx.mock
async def test_cancel_all_cancels_pending_orders_and_algo_orders(exchange: OkxExchange) -> None:
    respx.get(f"{BASE}/api/v5/trade/orders-pending").mock(
        return_value=httpx.Response(200, json=load_fixture("orders_pending_one"))
    )
    batch = respx.post(f"{BASE}/api/v5/trade/cancel-batch-orders").mock(
        return_value=httpx.Response(200, json=load_fixture("cancel_batch_orders"))
    )
    respx.get(f"{BASE}/api/v5/trade/orders-algo-pending").mock(
        return_value=httpx.Response(200, json=load_fixture("algo_pending_with_sl"))
    )
    algos = respx.post(f"{BASE}/api/v5/trade/cancel-algos").mock(
        return_value=httpx.Response(200, json=load_fixture("cancel_algos"))
    )

    # WATCH: the mocked pending lists never shrink, so one pass cancels once and the second pass
    # (which finds the same rows already cancelled by sCode) must still terminate.
    cancelled = await exchange.cancel_all()

    assert cancelled == 2
    assert batch.call_count == 1
    assert algos.call_count == 1


@respx.mock
async def test_closed_pnl_returns_only_entries_since_the_given_time(exchange: OkxExchange) -> None:
    replay_router(respx.mock)
    respx.get(f"{BASE}/api/v5/account/positions-history").mock(
        return_value=httpx.Response(200, json=load_fixture("positions_history"))
    )

    pnl = await exchange.closed_pnl(SYMBOL, since=datetime.fromtimestamp(1_766_300_000, tz=UTC))

    assert [(p.pnl, p.qty, p.exit_price) for p in pnl] == [
        (Decimal("6.3889"), Decimal("0.01"), Decimal("98100.2"))
    ]


@respx.mock
async def test_net_mode_is_required_at_startup(exchange: OkxExchange) -> None:
    config = load_fixture("account_config")
    config["data"][0]["posMode"] = "long_short_mode"
    respx.get(f"{BASE}/api/v5/account/config").mock(return_value=httpx.Response(200, json=config))

    with pytest.raises(PositionModeUnsupported):
        await exchange.ensure_net_mode()


@respx.mock
async def test_net_mode_passes(exchange: OkxExchange) -> None:
    respx.get(f"{BASE}/api/v5/account/config").mock(
        return_value=httpx.Response(200, json=load_fixture("account_config"))
    )

    await exchange.ensure_net_mode()


@respx.mock
async def test_equity_reads_usdt_not_total_equity(exchange: OkxExchange) -> None:
    respx.get(f"{BASE}/api/v5/account/balance").mock(
        return_value=httpx.Response(200, json=load_fixture("balance"))
    )

    balance = await exchange.equity()

    assert (balance.equity, balance.available) == (Decimal("10001.3"), Decimal("9675.1"))


@respx.mock
async def test_missing_usdt_balance_is_rejected(exchange: OkxExchange) -> None:
    empty = load_fixture("balance")
    empty["data"][0]["details"] = []
    respx.get(f"{BASE}/api/v5/account/balance").mock(return_value=httpx.Response(200, json=empty))

    with pytest.raises(ExchangeRejected):
        await exchange.equity()


def mount_pending_cancel(fixture: str) -> None:
    respx.get(f"{BASE}/api/v5/trade/orders-pending").mock(
        return_value=httpx.Response(200, json=load_fixture("orders_pending_one"))
    )
    respx.post(f"{BASE}/api/v5/trade/cancel-batch-orders").mock(
        return_value=httpx.Response(200, json=load_fixture(fixture))
    )
    respx.get(f"{BASE}/api/v5/trade/orders-algo-pending").mock(
        return_value=httpx.Response(200, json=load_fixture("algo_pending_empty"))
    )


@respx.mock
async def test_cancel_all_raises_unavailable_when_part_of_the_batch_is_rate_limited(
    exchange: OkxExchange,
) -> None:
    mount_pending_cancel("cancel_batch_partial_busy")

    with pytest.raises(ExchangeUnavailable) as caught:
        await exchange.cancel_all()

    assert caught.value.code == "50011"


@respx.mock
async def test_cancel_all_raises_rejected_when_the_exchange_refuses_a_cancel(
    exchange: OkxExchange,
) -> None:
    mount_pending_cancel("cancel_batch_refused")

    with pytest.raises(ExchangeRejected) as caught:
        await exchange.cancel_all()

    assert caught.value.code == "51000"


@respx.mock
async def test_cancel_all_accepts_an_order_that_is_already_filled_or_gone(
    exchange: OkxExchange,
) -> None:
    mount_pending_cancel("cancel_batch_already_gone")

    assert await exchange.cancel_all() == 0
