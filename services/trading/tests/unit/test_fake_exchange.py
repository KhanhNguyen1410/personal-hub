"""The knobs of `FakeExchange` that Task 7 and 8 tests rely on."""

from dataclasses import replace
from decimal import Decimal

import pytest
from bybit_replay import ENTRY, SYMBOL
from fake_exchange import FakeExchange

from trading.domain.errors import ExchangeRejected, OrderOutcomeUnknown


@pytest.fixture
def fake() -> FakeExchange:
    exchange = FakeExchange()
    exchange.set_price(SYMBOL, Decimal(97000))
    return exchange


async def test_fail_next_place_before_accept_leaves_no_order(fake: FakeExchange) -> None:
    fake.fail_next_place(with_=OrderOutcomeUnknown, after_accept=False)

    with pytest.raises(OrderOutcomeUnknown):
        await fake.place_entry(ENTRY)

    assert await fake.find_order(SYMBOL, ENTRY.client_order_id) is None
    assert await fake.positions() == []


async def test_fail_next_place_after_accept_still_fills_the_order(fake: FakeExchange) -> None:
    fake.fail_next_place(with_=OrderOutcomeUnknown, after_accept=True)

    with pytest.raises(OrderOutcomeUnknown):
        await fake.place_entry(ENTRY)

    found = await fake.find_order(SYMBOL, ENTRY.client_order_id)
    assert found is not None
    assert found.status == "filled"
    assert len(await fake.positions()) == 1


async def test_failure_is_staged_for_one_call_only(fake: FakeExchange) -> None:
    fake.fail_next_place(with_=OrderOutcomeUnknown)
    with pytest.raises(OrderOutcomeUnknown):
        await fake.place_entry(ENTRY)

    placed = await fake.place_entry(ENTRY)

    assert placed.status == "filled"


async def test_drop_stop_loss_on_next_fill_opens_a_naked_position(fake: FakeExchange) -> None:
    fake.drop_stop_loss_on_next_fill()

    await fake.place_entry(ENTRY)

    [position] = await fake.positions()
    assert (position.stop_loss, position.take_profit) == (None, None)


async def test_hit_stop_closes_at_stop_price_and_books_the_loss(fake: FakeExchange) -> None:
    await fake.place_entry(ENTRY)

    fake.hit_stop(SYMBOL)

    assert await fake.positions() == []
    balance = await fake.equity()
    assert balance.equity == Decimal(10000) + (ENTRY.stop_loss - Decimal(97000)) * ENTRY.qty


async def test_second_entry_on_the_same_symbol_is_rejected(fake: FakeExchange) -> None:
    await fake.place_entry(ENTRY)

    with pytest.raises(ExchangeRejected):
        await fake.place_entry(ENTRY)


async def test_invalid_client_order_id_is_refused(fake: FakeExchange) -> None:
    with pytest.raises(ValueError, match="clOrdId"):
        await fake.place_entry(replace(ENTRY, client_order_id="bad id"))
