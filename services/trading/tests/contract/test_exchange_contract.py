"""One behaviour contract, two adapters (LSP): `FakeExchange` and `BybitExchange`."""

import pytest
from bybit_replay import SYMBOL
from contract_harness import Harness

from trading.domain.errors import ExchangeRejected
from trading.domain.market import Side


async def test_closed_candles_are_ascending_and_exclude_the_open_candle(harness: Harness) -> None:
    candles = await harness.exchange.closed_candles(SYMBOL, limit=10)

    times = [c.open_at for c in candles]
    assert candles
    assert times == sorted(set(times))
    assert harness.open_candle_at not in times
    assert all(c.open_at.tzinfo is not None for c in candles)


async def test_place_entry_returns_filled_order_with_link_id(harness: Harness) -> None:
    placed = await harness.exchange.place_entry(harness.entry)

    assert placed.client_order_id == harness.entry.client_order_id
    assert placed.status == "filled"
    assert placed.exchange_order_id
    assert placed.filled_qty == harness.entry.qty
    assert placed.avg_price is not None


async def test_position_after_entry_carries_stop_loss(harness: Harness) -> None:
    await harness.exchange.place_entry(harness.entry)

    [position] = await harness.exchange.positions()

    assert position.symbol == SYMBOL
    assert position.side is Side.BUY
    assert position.size == harness.entry.qty
    assert position.stop_loss == harness.entry.stop_loss
    assert position.take_profit == harness.entry.take_profit


async def test_find_order_by_link_id_returns_none_when_absent(harness: Harness) -> None:
    assert await harness.exchange.find_order(SYMBOL, "neverplaced01") is None


async def test_find_order_by_link_id_finds_a_placed_order(harness: Harness) -> None:
    await harness.exchange.place_entry(harness.entry)

    found = await harness.exchange.find_order(SYMBOL, harness.entry.client_order_id)

    assert found is not None
    assert found.status == "filled"


async def test_set_leverage_twice_is_not_an_error(harness: Harness) -> None:
    await harness.exchange.set_leverage(SYMBOL, 3)
    await harness.exchange.set_leverage(SYMBOL, 3)


async def test_cancel_all_leaves_a_position_its_stop_loss(harness: Harness) -> None:
    await harness.exchange.place_entry(harness.entry)

    await harness.exchange.cancel_all()

    [position] = await harness.exchange.positions()
    assert position.stop_loss == harness.entry.stop_loss
    assert position.take_profit == harness.entry.take_profit


async def test_cancel_all_then_close_leaves_no_position(harness: Harness) -> None:
    await harness.exchange.place_entry(harness.entry)

    await harness.exchange.cancel_all()
    closed = await harness.exchange.close_position(SYMBOL, "hubclose0001")

    assert closed.client_order_id == "hubclose0001"
    assert await harness.exchange.positions() == []


async def test_close_without_a_position_is_rejected(harness: Harness) -> None:
    with pytest.raises(ExchangeRejected):
        await harness.exchange.close_position(SYMBOL, "hubclose0002")


async def test_rejected_order_raises_exchange_rejected_with_code(harness: Harness) -> None:
    expected = harness.reject_next_order()

    with pytest.raises(ExchangeRejected) as caught:
        await harness.exchange.place_entry(harness.entry)

    assert caught.value.code == expected
    assert await harness.exchange.positions() == []


async def test_instrument_rules_are_in_coin_units(harness: Harness) -> None:
    rules = await harness.exchange.instrument(SYMBOL)

    assert rules.symbol == SYMBOL
    assert rules.qty_step > 0
    assert rules.min_qty >= rules.qty_step
    assert harness.entry.qty % rules.qty_step == 0


async def test_equity_is_positive_and_available_not_above_equity(harness: Harness) -> None:
    balance = await harness.exchange.equity()

    assert 0 < balance.available <= balance.equity


async def test_last_price_is_positive(harness: Harness) -> None:
    assert await harness.exchange.last_price(SYMBOL) > 0
