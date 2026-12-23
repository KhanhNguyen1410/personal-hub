"""`SqlRiskStateStore` and `SqlSnapshotStore` on a real Postgres."""

from datetime import UTC, date, datetime
from decimal import Decimal

import pytest
from builders import stored_signal

from trading.adapters.db.risk_state import SqlRiskStateStore
from trading.adapters.db.snapshots import SqlSnapshotStore
from trading.adapters.db.trades import SqlTradeJournal
from trading.domain.errors import NotHalted
from trading.domain.journal import AccountSnapshot, TradeStatus
from trading.domain.market import Position, Side

pytestmark = pytest.mark.integration

NOW = datetime(2026, 3, 2, 3, 0, tzinfo=UTC)
DAY = date(2026, 3, 2)
LATER = datetime(2026, 3, 2, 3, 1, tzinfo=UTC)


async def test_day_start_equity_recorded_once_per_business_day(
    risk_state: SqlRiskStateStore,
) -> None:
    first = await risk_state.context(equity=Decimal(10000), day=DAY, open_symbols=frozenset())
    later = await risk_state.context(equity=Decimal(9700), day=DAY, open_symbols=frozenset())
    next_day = await risk_state.context(
        equity=Decimal(9700), day=date(2026, 3, 3), open_symbols=frozenset()
    )

    assert first.day_start_equity == Decimal(10000)
    assert (later.day_start_equity, later.equity) == (Decimal(10000), Decimal(9700))
    assert next_day.day_start_equity == Decimal(9700)


async def test_context_carries_open_symbols_halt_and_trades_today(
    risk_state: SqlRiskStateStore, journal: SqlTradeJournal
) -> None:
    trade_id = await journal.open_signal(stored_signal(), now=NOW)
    await journal.transition(trade_id, TradeStatus.PLACING, event="order", detail={}, now=NOW)  # type: ignore[arg-type]
    await risk_state.halt(by="hub", now=NOW)

    context = await risk_state.context(
        equity=Decimal(10000), day=DAY, open_symbols=frozenset({"BTCUSDT"})
    )

    assert context.halted
    assert context.trades_today == 1
    assert context.open_symbols == {"BTCUSDT"}


async def test_halt_twice_returns_the_same_halt_id(risk_state: SqlRiskStateStore) -> None:
    first = await risk_state.halt(by="hub", now=NOW)
    second = await risk_state.halt(by="telegram", now=NOW)

    assert second.halt_id == first.halt_id
    assert second.halted_by == "hub"
    assert await risk_state.is_halted()


async def test_release_then_halt_again_makes_a_new_halt_id(
    risk_state: SqlRiskStateStore, snapshots: SqlSnapshotStore
) -> None:
    first = await risk_state.halt(by="hub", now=NOW)
    await snapshots.save(
        AccountSnapshot(taken_at=LATER, equity=Decimal(1), available=Decimal(1), positions=())
    )
    await risk_state.release(now=NOW)
    released = await risk_state.halt_state()

    second = await risk_state.halt(by="hub", now=NOW)

    assert (released.halted, released.released_at) == (False, NOW)
    assert second.halt_id != first.halt_id


async def test_release_when_not_halted_raises(risk_state: SqlRiskStateStore) -> None:
    with pytest.raises(NotHalted):
        await risk_state.release(now=NOW)


async def test_fresh_database_is_not_halted(risk_state: SqlRiskStateStore) -> None:
    assert not await risk_state.is_halted()


async def test_snapshot_round_trips_positions_exactly(snapshots: SqlSnapshotStore) -> None:
    position = Position(
        symbol="BTCUSDT",
        side=Side.SELL,
        size=Decimal("0.123"),
        entry_price=Decimal("97450.5"),
        mark_price=Decimal("97400.1"),
        stop_loss=Decimal(98000),
        take_profit=None,
        unrealized_pnl=Decimal("6.2000001"),
    )
    snapshot = AccountSnapshot(
        taken_at=NOW,
        equity=Decimal("10000.123456789"),
        available=Decimal(9000),
        positions=(position,),
    )

    await snapshots.save(snapshot)

    assert await snapshots.latest() == snapshot


async def test_latest_snapshot_is_the_last_one_saved(snapshots: SqlSnapshotStore) -> None:
    assert await snapshots.latest() is None
    old = AccountSnapshot(taken_at=NOW, equity=Decimal(1), available=Decimal(1), positions=())
    new = AccountSnapshot(taken_at=NOW, equity=Decimal(2), available=Decimal(2), positions=())

    await snapshots.save(old)
    await snapshots.save(new)

    assert await snapshots.latest() == new


async def test_an_older_snapshot_never_replaces_a_newer_one(snapshots: SqlSnapshotStore) -> None:
    newer = AccountSnapshot(taken_at=LATER, equity=Decimal(2), available=Decimal(2), positions=())
    older = AccountSnapshot(taken_at=NOW, equity=Decimal(1), available=Decimal(1), positions=())

    await snapshots.save(newer)
    await snapshots.save(older)

    assert await snapshots.latest() == newer


async def test_day_start_recorded_by_the_sync_is_what_the_risk_gate_compares_with(
    risk_state: SqlRiskStateStore,
) -> None:
    await risk_state.record_day_start(day=DAY, equity=Decimal(10000))
    await risk_state.record_day_start(day=DAY, equity=Decimal(9500))  # later syncs change nothing

    context = await risk_state.context(equity=Decimal(9500), day=DAY, open_symbols=frozenset())

    assert context.day_start_equity == Decimal(10000)
