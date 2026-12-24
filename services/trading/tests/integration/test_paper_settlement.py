"""Stops and targets found in closed minutes, on Postgres: none missed, none invented, once each."""

import asyncio
import uuid
from datetime import timedelta
from decimal import Decimal

import pytest
from builders import stored_signal
from paper_world import (
    BTC,
    EQUITY,
    ETH,
    LONG,
    LONG_STOP_PNL,
    LONG_TARGET_PNL,
    OPENED,
    SHORT,
    SHORT_STOP_PNL,
    SHORT_TARGET_PNL,
    PaperWorld,
    minute_after,
)
from sqlalchemy import event, select
from sqlalchemy.exc import OperationalError
from sqlalchemy.ext.asyncio import AsyncEngine

from trading.adapters.db.tables import paper_positions
from trading.adapters.db.trades import SqlTradeJournal, SqlTradeReader
from trading.application.kill_switch import CloseForKill, ScanKillState
from trading.domain.errors import NO_POSITION_CODE, ExchangeRejected, ExchangeUnavailable
from trading.domain.journal import TradeFields, TradeStatus
from trading.domain.market import EntryOrder

pytestmark = pytest.mark.integration

ENTRIES = {BTC: LONG, ETH: SHORT}


@pytest.fixture
def world(engine: AsyncEngine) -> PaperWorld:
    return PaperWorld(engine)


async def checked_until(world: PaperWorld, symbol: str) -> object:
    async with world.engine.connect() as conn:
        return await conn.scalar(
            select(paper_positions.c.checked_until).where(paper_positions.c.symbol == symbol)
        )


@pytest.mark.parametrize(
    ("symbol", "price", "pnl"),
    [
        (BTC, "90", LONG_STOP_PNL),
        (BTC, "120", LONG_TARGET_PNL),
        (ETH, "110", SHORT_STOP_PNL),
        (ETH, "80", SHORT_TARGET_PNL),
    ],
    ids=["long-stop", "long-target", "short-stop", "short-target"],
)
async def test_a_touched_level_closes_the_position_and_books_the_pnl(
    world: PaperWorld, symbol: str, price: str, pnl: Decimal
) -> None:
    await world.exchange().place_entry(ENTRIES[symbol])
    world.minutes(symbol, 5, touch=(2, price))

    assert await world.exchange().positions() == []
    assert (await world.exchange().equity()).equity == EQUITY + pnl
    [booked] = await world.exchange().closed_pnl(symbol, since=OPENED)
    assert (booked.exit_price, booked.pnl) == (Decimal(price), pnl)
    assert booked.closed_at == minute_after(3)


async def test_a_worker_that_was_off_for_three_days_closes_at_the_right_minute(
    world: PaperWorld,
) -> None:
    await world.exchange().place_entry(LONG)
    world.minutes(BTC, 3 * 24 * 60 + 10, touch=(4111, "89"))
    world.market.set_price(BTC, Decimal(150))  # the price has long recovered

    assert await world.exchange().positions() == []

    [booked] = await world.exchange().closed_pnl(BTC, since=OPENED)
    assert (booked.closed_at, booked.pnl) == (minute_after(4112), LONG_STOP_PNL)


async def test_untouched_minutes_are_not_asked_for_again(world: PaperWorld) -> None:
    await world.exchange().place_entry(LONG)
    world.minutes(BTC, 5)

    [held] = await world.exchange().positions()

    assert held.symbol == BTC
    assert await checked_until(world, BTC) == minute_after(5)
    # The next scan starts there: minutes the source no longer has do not matter.
    world.minutes(BTC, 3, start=5, touch=(6, "90"))
    assert await world.exchange().positions() == []


async def test_a_missing_minute_changes_nothing(world: PaperWorld) -> None:
    await world.exchange().place_entry(LONG)
    world.minutes(BTC, 6, touch=(4, "80"))
    del world.market._minutes[BTC][2]

    with pytest.raises(ExchangeUnavailable):
        await world.exchange().positions()

    assert await checked_until(world, BTC) == minute_after(1)
    assert await world.exchange().closed_pnl(BTC, since=OPENED) == []


async def test_settlements_at_the_same_time_close_once(world: PaperWorld) -> None:
    await world.exchange().place_entry(LONG)
    world.minutes(BTC, 5, touch=(2, "90"))

    answers = await asyncio.gather(*(world.exchange().positions() for _ in range(5)))

    assert answers == [[]] * 5
    assert (await world.exchange().equity()).equity == EQUITY + LONG_STOP_PNL
    assert len(await world.exchange().closed_pnl(BTC, since=OPENED)) == 1


async def test_one_pair_without_a_price_does_not_stop_or_spoil_the_other(
    world: PaperWorld,
) -> None:
    await world.exchange().place_entry(LONG)
    await world.exchange().place_entry(SHORT)
    world.minutes(BTC, 5, touch=(2, "90"))
    world.minutes(ETH, 5, touch=(2, "80"))
    world.market.market_down = {BTC}

    with pytest.raises(ExchangeUnavailable):
        await world.exchange().positions()

    assert await world.exchange().closed_pnl(BTC, since=OPENED) == []
    [booked] = await world.exchange().closed_pnl(ETH, since=OPENED)
    assert booked.pnl == SHORT_TARGET_PNL
    world.market.market_down = set()
    assert await world.exchange().positions() == []
    assert (await world.exchange().equity()).equity == EQUITY + SHORT_TARGET_PNL + LONG_STOP_PNL


async def test_the_kill_switch_can_close_a_pair_while_the_other_has_no_price(
    world: PaperWorld,
) -> None:
    await world.exchange().place_entry(LONG)
    await world.exchange().place_entry(SHORT)
    world.market.market_down = {ETH}

    scan = await ScanKillState(exchange=world.exchange(), journal=SqlTradeJournal(world.engine))()
    placed = await world.exchange().close_position(BTC, "hubclose1")

    assert (scan.symbols, scan.clean) == ((BTC, ETH), False)
    assert placed.status == "filled"


async def test_a_new_entry_first_settles_the_old_position(world: PaperWorld) -> None:
    await world.exchange().place_entry(LONG)
    world.minutes(BTC, 5, touch=(2, "90"))

    second = EntryOrder(
        symbol=BTC,
        side=LONG.side,
        qty=LONG.qty,
        stop_loss=LONG.stop_loss,
        take_profit=LONG.take_profit,
        client_order_id="hublong2",
    )
    assert (await world.exchange().place_entry(second)).status == "filled"
    assert len(await world.exchange().closed_pnl(BTC, since=OPENED)) == 1


async def test_a_lost_commit_while_settling_is_retryable_not_unknown(
    world: PaperWorld, engine: AsyncEngine
) -> None:
    await world.exchange().place_entry(LONG)
    world.minutes(BTC, 5, touch=(2, "90"))

    def lose_the_answer(_: object) -> None:
        raise OperationalError("COMMIT", {}, ConnectionResetError("gone"))

    event.listen(engine.sync_engine, "commit", lose_the_answer)
    try:
        with pytest.raises(ExchangeUnavailable):
            await world.exchange().positions()
    finally:
        event.remove(engine.sync_engine, "commit", lose_the_answer)
    await engine.dispose()  # a real lost connection leaves the pool; the hook above keeps it
    assert await world.exchange().positions() == []


# --- with the parts that were already there -----------------------------------------------------


async def open_trade(world: PaperWorld, status: TradeStatus = TradeStatus.OPEN) -> uuid.UUID:
    """A trade the way TradeWorkflow leaves it, with its position on the paper account."""
    journal = SqlTradeJournal(world.engine)
    trade_id = await journal.open_signal(stored_signal(symbol=BTC), now=OPENED)
    assert isinstance(trade_id, uuid.UUID)
    fields = TradeFields(
        client_order_id=trade_id.hex,
        qty=LONG.qty,
        stop_loss=LONG.stop_loss,
        take_profit=LONG.take_profit,
    )
    await journal.transition(
        trade_id, TradeStatus.PLACING, event="order", detail={}, now=OPENED, fields=fields
    )
    await world.exchange().place_entry(
        EntryOrder(
            symbol=BTC,
            side=LONG.side,
            qty=LONG.qty,
            stop_loss=LONG.stop_loss,
            take_profit=LONG.take_profit,
            client_order_id=trade_id.hex,
        )
    )
    await journal.transition(trade_id, status, event="alert", detail={}, now=OPENED)
    return trade_id


@pytest.mark.parametrize("status", [TradeStatus.OPEN, TradeStatus.UNKNOWN])
async def test_sync_books_a_stopped_trade_once_with_one_note(
    world: PaperWorld, status: TradeStatus
) -> None:
    trade_id = await open_trade(world, status)
    world.minutes(BTC, 5, touch=(2, "90"))

    first = await world.sync()()
    second = await world.sync()()

    trade = (await SqlTradeReader(world.engine).get(trade_id)).trade
    assert trade.status is TradeStatus.CLOSED
    assert (trade.realized_pnl, trade.closed_at) == (LONG_STOP_PNL, minute_after(3))
    assert (first.closed, len(first.notes), second.closed, second.notes) == (1, 1, 0, ())


async def test_the_kill_switch_does_not_close_again_what_the_stop_just_closed(
    world: PaperWorld,
) -> None:
    await open_trade(world)
    world.minutes(BTC, 5, touch=(2, "90"))
    journal = SqlTradeJournal(world.engine)

    scan = ScanKillState(exchange=world.exchange(), journal=journal)
    before = await scan()
    closed = await CloseForKill(orders=world.exchange())(uuid.uuid4(), BTC, "run1", 1)
    after = await scan()

    assert (before.symbols, before.clean) == ((BTC,), False)  # a look needs no price, so no candles
    assert closed is None
    assert (after.symbols, after.clean) == ((BTC,), True)  # its trade is for the sync
    assert (await world.exchange().equity()).equity == EQUITY + LONG_STOP_PNL


async def test_kill_switch_and_sync_racing_on_a_touched_stop_book_one_close(
    world: PaperWorld,
) -> None:
    await world.exchange().place_entry(LONG)
    world.minutes(BTC, 5, touch=(2, "90"))

    results = await asyncio.gather(
        world.exchange().close_position(BTC, "hubkill1"),
        world.exchange().positions(),
        world.exchange().close_position(BTC, "hubkill2"),
        return_exceptions=True,
    )

    refused = [r for r in results if isinstance(r, ExchangeRejected)]
    assert [r.code for r in refused] == [NO_POSITION_CODE] * 2
    [booked] = await world.exchange().closed_pnl(BTC, since=OPENED - timedelta(minutes=1))
    assert (await world.exchange().equity()).equity == EQUITY + booked.pnl
