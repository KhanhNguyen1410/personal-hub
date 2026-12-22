"""Khánh's release rule (22/12/2026): a clean snapshot taken after the halt, and no live order."""

import asyncio
import uuid
from datetime import UTC, datetime, timedelta
from decimal import Decimal

import pytest
from builders import stored_signal
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncEngine

from trading.adapters.db.risk_state import SqlRiskStateStore
from trading.adapters.db.snapshots import SqlSnapshotStore
from trading.adapters.db.trades import SqlTradeJournal, SqlTradeReader
from trading.domain.errors import (
    NoSnapshotAfterHalt,
    NotHalted,
    PositionsStillOpen,
    TradesStillLive,
    TradingHalted,
)
from trading.domain.journal import AccountSnapshot, TradeStatus
from trading.domain.market import Position, Side

pytestmark = pytest.mark.integration

HALTED_AT = datetime(2026, 3, 2, 3, 0, tzinfo=UTC)
AFTER = HALTED_AT + timedelta(minutes=1)
BEFORE = HALTED_AT - timedelta(minutes=1)
ROUNDS = 10
LOCK_WAIT_SECONDS = 0.3


def snapshot(taken_at: datetime, *, positions: tuple[Position, ...] = ()) -> AccountSnapshot:
    return AccountSnapshot(
        taken_at=taken_at, equity=Decimal(1), available=Decimal(1), positions=positions
    )


def a_position() -> Position:
    return Position(
        symbol="BTC-USDT-SWAP",
        side=Side.BUY,
        size=Decimal(1),
        entry_price=Decimal(100),
        mark_price=Decimal(100),
        stop_loss=Decimal(98),
        take_profit=None,
        unrealized_pnl=Decimal(0),
    )


async def live_trade(journal: SqlTradeJournal, status: TradeStatus) -> None:
    trade_id = await journal.open_signal(stored_signal(), now=HALTED_AT)
    assert isinstance(trade_id, uuid.UUID)
    if status is TradeStatus.AWAITING_APPROVAL:
        return
    await journal.transition(trade_id, TradeStatus.PLACING, event="order", detail={}, now=HALTED_AT)
    if status is not TradeStatus.PLACING:
        await journal.transition(trade_id, status, event="order", detail={}, now=HALTED_AT)


async def test_release_without_any_snapshot_is_refused(risk_state: SqlRiskStateStore) -> None:
    await risk_state.halt(by="hub", now=HALTED_AT)

    with pytest.raises(NoSnapshotAfterHalt):
        await risk_state.release(now=AFTER)

    assert await risk_state.is_halted()


@pytest.mark.parametrize("taken_at", [BEFORE, HALTED_AT], ids=["before_halt", "same_instant"])
async def test_release_with_a_snapshot_not_strictly_after_the_halt_is_refused(
    risk_state: SqlRiskStateStore, snapshots: SqlSnapshotStore, taken_at: datetime
) -> None:
    await snapshots.save(snapshot(taken_at))  # empty, but it proves nothing about after the halt
    await risk_state.halt(by="hub", now=HALTED_AT)

    with pytest.raises(NoSnapshotAfterHalt):
        await risk_state.release(now=AFTER)

    assert await risk_state.is_halted()


async def test_release_with_a_position_in_the_post_halt_snapshot_is_refused(
    risk_state: SqlRiskStateStore, snapshots: SqlSnapshotStore
) -> None:
    await risk_state.halt(by="hub", now=HALTED_AT)
    await snapshots.save(snapshot(AFTER, positions=(a_position(),)))

    with pytest.raises(PositionsStillOpen):
        await risk_state.release(now=AFTER)


@pytest.mark.parametrize("status", [TradeStatus.PLACING, TradeStatus.OPEN, TradeStatus.UNKNOWN])
async def test_release_with_a_live_order_in_the_journal_is_refused(
    risk_state: SqlRiskStateStore,
    snapshots: SqlSnapshotStore,
    journal: SqlTradeJournal,
    status: TradeStatus,
) -> None:
    await live_trade(journal, status)
    await risk_state.halt(by="hub", now=HALTED_AT)
    await snapshots.save(snapshot(AFTER))

    with pytest.raises(TradesStillLive):
        await risk_state.release(now=AFTER)


async def test_a_trade_still_awaiting_approval_does_not_block_release(
    risk_state: SqlRiskStateStore, snapshots: SqlSnapshotStore, journal: SqlTradeJournal
) -> None:
    await live_trade(journal, TradeStatus.AWAITING_APPROVAL)  # no order was ever sent
    await risk_state.halt(by="hub", now=HALTED_AT)
    await snapshots.save(snapshot(AFTER))

    await risk_state.release(now=AFTER)

    assert not await risk_state.is_halted()


async def test_release_succeeds_with_a_clean_post_halt_snapshot_and_no_live_order(
    risk_state: SqlRiskStateStore, snapshots: SqlSnapshotStore
) -> None:
    await risk_state.halt(by="hub", now=HALTED_AT)
    await snapshots.save(snapshot(AFTER))

    await risk_state.release(now=AFTER)

    state = await risk_state.halt_state()
    assert (state.halted, state.released_at) == (False, AFTER)


async def test_release_waits_for_the_row_lock_of_the_risk_state(
    risk_state: SqlRiskStateStore, snapshots: SqlSnapshotStore, engine: AsyncEngine
) -> None:
    await risk_state.halt(by="hub", now=HALTED_AT)
    await snapshots.save(snapshot(AFTER))

    async with engine.begin() as holder:
        await holder.execute(text("SELECT 1 FROM trading.halt_state WHERE id = 1 FOR UPDATE"))
        release = asyncio.create_task(risk_state.release(now=AFTER))
        await asyncio.sleep(LOCK_WAIT_SECONDS)
        blocked = not release.done()
    await release

    assert blocked
    assert not await risk_state.is_halted()


async def test_halt_racing_a_release_is_never_lost(
    risk_state: SqlRiskStateStore, snapshots: SqlSnapshotStore
) -> None:
    for round_number in range(ROUNDS):
        first = await risk_state.halt(by="hub", now=HALTED_AT + timedelta(hours=round_number))
        taken = HALTED_AT + timedelta(hours=round_number, minutes=1)
        await snapshots.save(snapshot(taken))

        await asyncio.gather(
            risk_state.release(now=taken),
            risk_state.halt(by="telegram", now=taken),
            return_exceptions=True,
        )

        # Either order is a valid serial history. A lost halt would be a state no order explains:
        # halted again under the old id, or not halted under a new one.
        after = await risk_state.halt_state()
        assert (after.halted, after.halt_id != first.halt_id) in {(True, True), (False, False)}
        if after.halted:
            await snapshots.save(snapshot(taken + timedelta(minutes=1)))
            await risk_state.release(now=taken + timedelta(minutes=2))


async def test_release_when_not_halted_still_raises_not_halted(
    risk_state: SqlRiskStateStore,
) -> None:
    with pytest.raises(NotHalted):
        await risk_state.release(now=AFTER)


async def test_placing_is_refused_while_halted_and_the_trade_stays_put(
    risk_state: SqlRiskStateStore, journal: SqlTradeJournal, engine: AsyncEngine
) -> None:
    trade_id = await journal.open_signal(stored_signal(), now=HALTED_AT)
    assert isinstance(trade_id, uuid.UUID)
    await risk_state.halt(by="hub", now=HALTED_AT)

    with pytest.raises(TradingHalted):
        await journal.transition(trade_id, TradeStatus.PLACING, event="order", detail={}, now=AFTER)

    detail = await SqlTradeReader(engine).get(trade_id)
    assert detail.trade.status is TradeStatus.AWAITING_APPROVAL
    assert [e.kind for e in detail.events] == ["signal"]


async def test_a_trade_can_still_be_declined_while_halted(
    risk_state: SqlRiskStateStore, journal: SqlTradeJournal
) -> None:
    trade_id = await journal.open_signal(stored_signal(), now=HALTED_AT)
    assert isinstance(trade_id, uuid.UUID)
    await risk_state.halt(by="hub", now=HALTED_AT)

    await journal.transition(
        trade_id, TradeStatus.REJECTED_BY_RISK, event="risk", detail={}, now=AFTER
    )


async def test_placing_waits_for_a_release_in_progress_then_goes_ahead(
    risk_state: SqlRiskStateStore, journal: SqlTradeJournal, engine: AsyncEngine
) -> None:
    """Release first: the unlock is legitimate, so placing afterwards is too."""
    trade_id = await journal.open_signal(stored_signal(), now=HALTED_AT)
    assert isinstance(trade_id, uuid.UUID)
    await risk_state.halt(by="hub", now=HALTED_AT)

    async with engine.begin() as releasing:
        await releasing.execute(text("SELECT 1 FROM trading.halt_state WHERE id = 1 FOR UPDATE"))
        placing = asyncio.create_task(
            journal.transition(trade_id, TradeStatus.PLACING, event="order", detail={}, now=AFTER)
        )
        await asyncio.sleep(LOCK_WAIT_SECONDS)
        waited = not placing.done()
        await releasing.execute(text("UPDATE trading.halt_state SET halted = false WHERE id = 1"))
    await placing

    assert waited
    detail = await SqlTradeReader(engine).get(trade_id)
    assert detail.trade.status is TradeStatus.PLACING


async def test_release_waits_for_a_placing_in_progress_then_refuses(
    risk_state: SqlRiskStateStore,
    snapshots: SqlSnapshotStore,
    journal: SqlTradeJournal,
    engine: AsyncEngine,
) -> None:
    """Placing first (it saw not halted): release must see that trade and refuse."""
    trade_id = await journal.open_signal(stored_signal(), now=HALTED_AT)
    assert isinstance(trade_id, uuid.UUID)
    await risk_state.halt(by="hub", now=HALTED_AT)
    await snapshots.save(snapshot(AFTER))

    async with engine.begin() as placing:
        # What `transition` holds while it moves a trade to placing: a share lock on the halt row.
        await placing.execute(text("SELECT 1 FROM trading.halt_state WHERE id = 1 FOR SHARE"))
        release = asyncio.create_task(risk_state.release(now=AFTER))
        await asyncio.sleep(LOCK_WAIT_SECONDS)
        waited = not release.done()
        await placing.execute(
            text("UPDATE trading.trades SET status = 'placing' WHERE id = :id"), {"id": trade_id}
        )

    assert waited
    with pytest.raises(TradesStillLive):
        await release
    assert await risk_state.is_halted()


async def test_a_second_halt_after_release_is_never_dated_before_the_release(
    risk_state: SqlRiskStateStore, snapshots: SqlSnapshotStore
) -> None:
    await risk_state.halt(by="hub", now=HALTED_AT)
    await snapshots.save(snapshot(AFTER))
    await risk_state.release(now=AFTER + timedelta(minutes=5))

    again = await risk_state.halt(by="hub", now=HALTED_AT)  # the caller's clock read was early

    assert again.halted_at == AFTER + timedelta(minutes=5)
