"""`SyncAccount`: snapshot every run, close what the exchange closed, sweep orphaned `placing`.

Money rules pinned here (plan-p4 Task 8 + carried items): the snapshot is stamped BEFORE the
exchange is read; a `placing` trade is reconciled by `clOrdId` and never resent; `unknown` is only
reported.
"""

import uuid
from dataclasses import replace
from datetime import UTC, date, datetime, timedelta
from decimal import Decimal

import pytest
from builders import stored_signal
from exchange_probe import ExchangeProbe
from fake_exchange import FakeExchange
from fake_starter import FakeKillSwitchStarter
from memory_trading import MemorySnapshots, MemoryTradingState

from hub_common.temporal.retry import OUTAGE_BUDGET
from trading.adapters.temporal.workflows import (
    DB_TIMEOUT,
    ORDER_TIMEOUT,
    RECONCILE_BUDGET,
    RISK_TIMEOUT,
    SEND_TIMEOUT,
)
from trading.application.sync import PLACING_ORPHAN_AFTER, SyncAccount, SyncReport
from trading.bootstrap import approval_orphan_after
from trading.domain.errors import OrderOutcomeUnknown
from trading.domain.journal import TradeStatus
from trading.domain.market import (
    ClosedPnl,
    EntryOrder,
    OrderStatus,
    PlacedOrder,
    Side,
    Signal,
)
from trading.domain.trade import close_client_order_id, entry_client_order_id
from trading.settings import MAX_APPROVAL_TTL_SECONDS, TradingSettings

SYMBOL = "BTCUSDT"
NOW = datetime(2026, 12, 22, 3, 0, tzinfo=UTC)  # minute 0: the hourly reminder minute
PRICE = Decimal(100000)
APPROVAL_ORPHAN_AFTER = timedelta(hours=3)
STOP = Decimal(99000)
QTY = Decimal("0.05")
S = TradeStatus


def signal() -> Signal:
    return stored_signal(symbol=SYMBOL)


def entry(trade_id: uuid.UUID) -> EntryOrder:
    return EntryOrder(
        symbol=SYMBOL,
        side=Side.BUY,
        qty=QTY,
        stop_loss=STOP,
        take_profit=Decimal(102000),
        client_order_id=entry_client_order_id(trade_id),
    )


class World:
    """Exchange, journal and snapshot store, wired the way the activity wires them."""

    def __init__(self, now: datetime = NOW) -> None:
        self.now = now
        self.exchange = FakeExchange(clock=lambda: self.now)
        self.exchange.set_price(SYMBOL, PRICE)
        self.probe = ExchangeProbe(self.exchange)
        self.journal = MemoryTradingState()
        self.snapshots = MemorySnapshots()
        self.starter = FakeKillSwitchStarter()

    def sync(self) -> SyncAccount:
        return SyncAccount(
            exchange=self.probe,
            journal=self.journal,
            snapshots=self.snapshots,
            risk_state=self.journal,
            starter=self.starter,
            clock=lambda: self.now,
            approval_orphan_after=APPROVAL_ORPHAN_AFTER,
        )

    async def run(self) -> SyncReport:
        return await self.sync()()

    def status(self, trade_id: uuid.UUID) -> TradeStatus:
        return self.journal.status(trade_id)


@pytest.fixture
def world() -> World:
    return World()


async def test_sync_saves_a_snapshot_every_run(world: World) -> None:
    await world.run()
    world.now += timedelta(minutes=1)
    await world.run()

    assert [s.taken_at for s in world.snapshots.saved] == [NOW, NOW + timedelta(minutes=1)]
    assert world.snapshots.saved[0].equity == Decimal(10000)


async def test_sync_snapshot_carries_the_positions_on_the_exchange(world: World) -> None:
    trade_id = uuid.uuid4()
    await world.exchange.place_entry(entry(trade_id))

    await world.run()

    (snapshot,) = world.snapshots.saved
    assert [(p.symbol, p.stop_loss) for p in snapshot.positions] == [(SYMBOL, STOP)]


async def test_sync_stamps_the_snapshot_with_the_time_before_the_exchange_was_read() -> None:
    # WATCH: release trusts "taken_at > halted_at" to mean "the exchange was read after the halt".
    # A stamp taken after the read could label an older picture with a newer time. The clock moves
    # on at every call, so a second call after the read would give a later stamp and fail here.
    world = World()
    ticks = iter(NOW + timedelta(seconds=n) for n in range(100))
    world.probe.now = lambda: NOW + timedelta(seconds=50)  # the read happens "later" than any tick
    sync = SyncAccount(
        exchange=world.probe,
        journal=world.journal,
        snapshots=world.snapshots,
        risk_state=world.journal,
        starter=world.starter,
        clock=lambda: next(ticks),
        approval_orphan_after=APPROVAL_ORPHAN_AFTER,
    )

    await sync()

    (snapshot,) = world.snapshots.saved
    assert snapshot.taken_at == NOW  # the very first tick: nothing after the read feeds the stamp
    assert world.probe.clock_at_positions[0] > snapshot.taken_at


async def test_sync_closes_trade_when_exchange_position_is_gone(world: World) -> None:
    trade_id = world.journal.seed(
        S.OPEN,
        signal=signal(),
        client_order_id=entry_client_order_id(uuid.uuid4()),
        opened_at=NOW - timedelta(hours=1),
        qty=QTY,
    )
    await world.exchange.place_entry(entry(trade_id))
    world.exchange.hit_stop(SYMBOL)  # loses (99000 - 100000) * 0.05 = -50

    report = await world.run()

    assert report.closed == 1
    assert world.status(trade_id) is S.CLOSED
    fields = world.journal.fields(trade_id)
    assert fields["realized_pnl"] == Decimal(-50)
    assert fields["closed_at"] == NOW
    assert "fees" not in fields  # positions-history gives pnl net of fees; no separate figure
    (note,) = report.notes
    assert (note.severity, SYMBOL in note.title, "-50" in note.title) == ("info", True, True)


async def test_sync_leaves_trade_open_while_its_position_is_on_the_exchange(world: World) -> None:
    trade_id = world.journal.seed(S.OPEN, signal=signal(), opened_at=NOW - timedelta(hours=1))
    await world.exchange.place_entry(entry(trade_id))

    report = await world.run()

    assert (report.closed, world.status(trade_id)) == (0, S.OPEN)


async def test_sync_waits_when_the_position_is_gone_but_no_pnl_record_exists_yet(
    world: World,
) -> None:
    trade_id = world.journal.seed(S.OPEN, signal=signal(), opened_at=NOW - timedelta(hours=1))

    report = await world.run()

    assert (report.closed, world.status(trade_id)) == (0, S.OPEN)


async def test_sync_ignores_a_pnl_record_older_than_the_trade(world: World) -> None:
    earlier = uuid.uuid4()
    await world.exchange.place_entry(entry(earlier))
    world.now = NOW - timedelta(hours=2)
    world.exchange.hit_stop(SYMBOL)  # an earlier trade's close
    world.now = NOW
    trade_id = world.journal.seed(S.OPEN, signal=signal(), opened_at=NOW - timedelta(hours=1))

    report = await world.run()

    assert (report.closed, world.status(trade_id)) == (0, S.OPEN)


async def test_sync_leaves_unknown_trades_for_a_human(world: World) -> None:
    trade_id = world.journal.seed(S.UNKNOWN, signal=signal(), opened_at=NOW - timedelta(hours=1))

    report = await world.run()

    assert world.status(trade_id) is S.UNKNOWN
    assert report.closed == 0
    assert [n.severity for n in report.notes] == ["critical"]  # the hourly reminder


async def test_sync_reminds_about_unknown_trades_only_once_an_hour(world: World) -> None:
    world.journal.seed(S.UNKNOWN, signal=signal(), opened_at=NOW - timedelta(hours=1))
    world.now = NOW + timedelta(minutes=1)

    report = await world.run()

    assert report.notes == ()


# --- stuck `awaiting_approval` (final review S5) ----------------------------------------------
def waiting_since(world: World, created_at: datetime) -> uuid.UUID:
    return world.journal.seed(S.AWAITING_APPROVAL, signal=signal(), created_at=created_at)


async def test_awaiting_approval_past_every_workflow_budget_is_cancelled_and_reported(
    world: World,
) -> None:
    # Its workflow died (approval or a mark ran out of retries): the row would block the pair
    # forever through uq_trades_live_symbol.
    trade_id = waiting_since(world, NOW - APPROVAL_ORPHAN_AFTER - timedelta(seconds=1))

    report = await world.run()

    assert world.status(trade_id) is S.CANCELLED_STALE
    assert world.journal.trades[trade_id].reject_reason == "approval_abandoned"
    (note,) = report.notes
    assert note.severity == "warning"
    assert SYMBOL in note.title


async def test_awaiting_approval_within_the_budget_is_left_to_its_workflow(world: World) -> None:
    trade_id = waiting_since(world, NOW - APPROVAL_ORPHAN_AFTER + timedelta(seconds=1))

    report = await world.run()

    assert world.status(trade_id) is S.AWAITING_APPROVAL
    assert report.notes == ()


# --- orphaned `placing` (carried item b) ------------------------------------------------------
def old_placing(world: World) -> uuid.UUID:
    placed_at = NOW - PLACING_ORPHAN_AFTER - timedelta(seconds=1)
    trade_id = uuid.uuid4()
    return world.journal.seed(
        S.PLACING,
        signal=signal(),
        client_order_id=entry_client_order_id(trade_id),
        opened_at=placed_at,
        stop_loss=STOP,
    )


async def land(world: World, trade_id: uuid.UUID, **changes: object) -> None:
    """The order exists on the exchange under the id the journal holds (`changes` alter it)."""
    ref = next(r for r in await world.journal.live_trades() if r.id == trade_id)
    assert ref.client_order_id is not None
    order = replace(entry(uuid.UUID(ref.client_order_id)), **changes)  # type: ignore[arg-type]
    await world.exchange.place_entry(order)


async def test_orphaned_placing_with_a_landed_order_and_a_stop_becomes_open(
    world: World,
) -> None:
    trade_id = old_placing(world)
    await land(world, trade_id)
    placed_before = world.probe.calls["place_entry"]

    await world.run()

    assert world.status(trade_id) is S.OPEN
    assert world.probe.calls["place_entry"] == placed_before == 0  # never resent


async def test_orphaned_placing_with_a_landed_order_but_no_position_yet_becomes_open(
    world: World,
) -> None:
    # The position may already be gone (stop hit); the next run books it through closed_pnl.
    trade_id = old_placing(world)
    await land(world, trade_id)
    world.exchange.hit_stop(SYMBOL)

    await world.run()

    assert world.status(trade_id) is S.OPEN


async def test_orphaned_placing_whose_position_has_no_stop_is_closed_and_flagged(
    world: World,
) -> None:
    trade_id = old_placing(world)
    world.exchange.drop_stop_loss_on_next_fill()
    await land(world, trade_id)

    report = await world.run()

    assert world.status(trade_id) is S.UNKNOWN
    assert world.probe.closes == [(SYMBOL, close_client_order_id(trade_id))]
    assert await world.exchange.positions() == []
    assert any(n.severity == "critical" for n in report.notes)


async def test_orphan_close_that_died_unfilled_is_not_reported_as_closed(world: World) -> None:
    trade_id = old_placing(world)
    world.exchange.drop_stop_loss_on_next_fill()
    await land(world, trade_id)
    world.probe.close_answer = PlacedOrder(
        client_order_id=close_client_order_id(trade_id),
        exchange_order_id="x-dead",
        status="cancelled",
        filled_qty=Decimal(0),
        avg_price=None,
    )

    report = await world.run()

    (note,) = [n for n in report.notes if n.severity == "critical"]
    assert "đã đóng khẩn cấp" not in note.title
    assert "vị thế còn" in note.title
    assert world.status(trade_id) is S.UNKNOWN


async def test_orphaned_placing_whose_order_died_unfilled_becomes_failed(world: World) -> None:
    trade_id = old_placing(world)
    world.exchange.answer_next_place_with_status("rejected")
    await land(world, trade_id)

    await world.run()

    assert world.status(trade_id) is S.FAILED
    assert await world.exchange.positions() == []


async def test_orphaned_placing_that_the_exchange_never_heard_of_becomes_unknown_and_alerts(
    world: World,
) -> None:
    trade_id = old_placing(world)

    report = await world.run()

    assert world.status(trade_id) is S.UNKNOWN
    assert [n.severity for n in report.notes] == ["critical"]
    assert world.probe.calls["place_entry"] == 0


async def test_placing_younger_than_the_reconcile_budget_is_left_alone(world: World) -> None:
    trade_id = uuid.uuid4()
    young = world.journal.seed(
        S.PLACING,
        signal=signal(),
        client_order_id=entry_client_order_id(trade_id),
        opened_at=NOW - PLACING_ORPHAN_AFTER + timedelta(seconds=1),
    )

    await world.run()

    assert world.status(young) is S.PLACING
    assert world.probe.calls["find_order"] == 0  # its workflow is still looking itself


async def test_orphan_sweep_keeps_placing_when_the_exchange_cannot_answer(world: World) -> None:
    trade_id = old_placing(world)
    world.probe.fail_find = True

    report = await world.run()

    assert world.status(trade_id) is S.PLACING  # ask again next minute; never guess
    assert report.notes == ()


def test_orphan_threshold_outlasts_the_whole_placing_phase_of_the_trade_workflow() -> None:
    # `placing` lasts: place_entry (SEND_TIMEOUT) + reconcile + verify (HTTP_CALL: 5 tries) +
    # emergency close +
    # reconcile of the close + the final mark. Sync must not touch a trade its workflow still runs.
    # HTTP_CALL: 5 attempts of ORDER_TIMEOUT each, backing off up to 30 s twice.
    verify = ORDER_TIMEOUT * 5 + timedelta(seconds=30) * 2
    send_and_reconcile = SEND_TIMEOUT + RECONCILE_BUDGET
    phase = send_and_reconcile + verify + send_and_reconcile + DB_TIMEOUT

    # A worker restart pauses the workflow, not the clock: keep a margin.
    assert phase * 1.5 < PLACING_ORPHAN_AFTER


async def test_orphan_sweep_skips_a_trade_its_workflow_moved_meanwhile(world: World) -> None:
    trade_id = old_placing(world)
    await land(world, trade_id)

    async def workflow_gets_there_first() -> None:
        world.journal.trades[trade_id].status = S.OPEN  # mark_open committed during the lookup

    world.probe.on_find = workflow_gets_there_first

    report = await world.run()  # must not raise InvalidTransition

    assert world.status(trade_id) is S.OPEN
    assert report.notes == ()
    assert world.probe.calls["close_position"] == 0


async def test_orphan_emergency_close_with_a_lost_answer_is_not_sent_again(world: World) -> None:
    trade_id = old_placing(world)
    world.exchange.drop_stop_loss_on_next_fill()
    await land(world, trade_id)
    world.exchange.fail_next_place(with_=OrderOutcomeUnknown, after_accept=True)

    first = await world.run()
    second = await world.run()  # the activity retry / the next minute

    assert world.probe.calls["close_position"] == 1  # `unknown` was written BEFORE it was sent
    assert any(n.severity == "critical" for n in first.notes)
    # The second run has the exchange's evidence: flat, and the whole entry is in closed-pnl.
    assert (world.status(trade_id), second.closed) == (S.CLOSED, 1)


async def test_orphan_sweep_does_not_close_again_when_an_x_close_already_exists(
    world: World,
) -> None:
    trade_id = old_placing(world)
    world.exchange.drop_stop_loss_on_next_fill()
    await land(world, trade_id)
    x_id = close_client_order_id(trade_id)
    world.exchange._orders[x_id] = PlacedOrder(  # the trade workflow's own close, still settling
        client_order_id=x_id,
        exchange_order_id="x-1",
        status="filled",
        filled_qty=QTY,
        avg_price=PRICE,
    )

    await world.run()

    assert world.probe.calls["close_position"] == 0
    assert world.status(trade_id) is S.UNKNOWN


async def test_orphan_whose_position_has_a_different_stop_is_closed(world: World) -> None:
    trade_id = old_placing(world)
    await land(world, trade_id, stop_loss=Decimal(98000))  # not the planned 99000

    await world.run()

    assert world.status(trade_id) is S.UNKNOWN
    assert world.probe.closes == [(SYMBOL, close_client_order_id(trade_id))]


async def test_orphan_whose_position_is_on_the_other_side_is_closed(world: World) -> None:
    trade_id = old_placing(world)
    await land(world, trade_id, side=Side.SELL)

    await world.run()

    assert world.status(trade_id) is S.UNKNOWN
    assert world.probe.calls["close_position"] == 1


# --- halted with a position (M6, Khánh's decision: sync starts a new kill round) --------------
async def test_sync_starts_a_new_kill_round_and_alerts_while_halted_with_a_position(
    world: World,
) -> None:
    world.journal.halted = True
    await world.exchange.place_entry(entry(uuid.uuid4()))

    report = await world.run()

    assert world.starter.started == [world.journal.halt_id]
    assert [n.severity for n in report.notes] == ["critical"]
    assert SYMBOL in report.notes[0].title


async def test_sync_does_not_start_a_second_kill_while_one_is_running(world: World) -> None:
    world.journal.halted = True
    world.starter.running = True
    await world.exchange.place_entry(entry(uuid.uuid4()))

    report = await world.run()

    assert world.starter.started == []
    assert [n.severity for n in report.notes] == ["critical"]  # still alarming: a position stands


async def test_sync_alerts_even_when_the_new_kill_round_cannot_be_started(world: World) -> None:
    world.journal.halted = True
    world.starter.fail = True
    await world.exchange.place_entry(entry(uuid.uuid4()))

    report = await world.run()  # must not raise: sync has its own work to finish

    assert [n.severity for n in report.notes] == ["critical"]
    assert world.snapshots.saved  # the snapshot was kept


async def test_sync_does_nothing_about_kill_when_there_is_nothing_open(world: World) -> None:
    world.journal.halted = True

    report = await world.run()

    assert (report.notes, world.starter.started) == ((), [])


async def test_sync_does_nothing_about_kill_while_not_halted(world: World) -> None:
    await world.exchange.place_entry(entry(uuid.uuid4()))

    report = await world.run()

    assert (report.notes, world.starter.started) == ((), [])


# --- several close records (M11) --------------------------------------------------------------
async def test_sync_sums_the_pnl_of_several_records_since_the_trade_opened(world: World) -> None:
    trade_id = world.journal.seed(
        S.OPEN, signal=signal(), opened_at=NOW - timedelta(hours=1), qty=QTY * 2
    )
    first, second = uuid.uuid4(), uuid.uuid4()
    await world.exchange.place_entry(entry(first))
    world.now = NOW - timedelta(minutes=10)
    world.exchange.hit_stop(SYMBOL)  # -50: a partial close, then the rest
    world.exchange.set_price(SYMBOL, PRICE)
    await world.exchange.place_entry(entry(second))
    world.now = NOW
    world.exchange.hit_stop(SYMBOL)  # -50

    report = await world.run()

    assert report.closed == 1
    assert world.journal.fields(trade_id)["realized_pnl"] == Decimal(-100)
    assert world.journal.fields(trade_id)["closed_at"] == NOW  # the latest record


@pytest.mark.parametrize("sweep", [True, False])
async def test_sync_never_sends_an_order(world: World, *, sweep: bool) -> None:
    if sweep:
        old_placing(world)

    await world.run()

    assert world.probe.calls["place_entry"] == 0


def test_stale_approval_threshold_outlasts_every_wait_of_a_live_trade_workflow() -> None:
    # create + read + expire approval may each ride out a core outage, on top of the TTL itself.
    settings = TradingSettings(approval_ttl_seconds=MAX_APPROVAL_TTL_SECONDS)
    longest_wait = timedelta(seconds=MAX_APPROVAL_TTL_SECONDS) + 3 * OUTAGE_BUDGET

    assert approval_orphan_after(settings) > longest_wait + RISK_TIMEOUT


# --- code review C2: `unknown` leaves on exchange evidence only ---------------------------------
def unknown_trade(world: World, *, qty: Decimal | None = QTY) -> uuid.UUID:
    return world.journal.seed(
        S.UNKNOWN,
        signal=signal(),
        client_order_id=entry_client_order_id(uuid.uuid4()),
        opened_at=NOW - timedelta(hours=1),
        stop_loss=STOP,
        qty=qty,
    )


def close_record(qty: Decimal, pnl: str = "-20", entry_price: str = "100250") -> ClosedPnl:
    return ClosedPnl(
        symbol=SYMBOL,
        order_id=f"close-{qty}-{pnl}",
        closed_at=NOW - timedelta(minutes=1),
        qty=qty,
        entry_price=Decimal(entry_price),
        exit_price=Decimal(99000),
        pnl=Decimal(pnl),
    )


def entry_filled(
    world: World, trade_id: uuid.UUID, qty: Decimal = QTY, status: OrderStatus = "filled"
) -> None:
    """The exchange knows this trade's own entry order; `qty` of it filled."""
    link = str(world.journal.fields(trade_id)["client_order_id"])
    world.exchange._orders[link] = PlacedOrder(
        client_order_id=link,
        exchange_order_id="own-entry",
        status=status,
        filled_qty=qty,
        avg_price=PRICE,
    )


async def test_unknown_trade_is_closed_once_flat_with_its_whole_qty_in_closed_pnl(
    world: World,
) -> None:
    trade_id = unknown_trade(world)
    entry_filled(world, trade_id)
    world.exchange.book_pnl(close_record(QTY))

    report = await world.run()

    assert (world.status(trade_id), report.closed) == (S.CLOSED, 1)
    assert world.journal.fields(trade_id)["realized_pnl"] == Decimal(-20)
    assert [n.severity for n in report.notes] == ["info"]


async def test_a_manual_close_does_not_close_an_unknown_trade_that_never_filled(
    world: World,
) -> None:
    # Same pair, later, larger: someone else's PnL must not end this trade (re-review I1).
    trade_id = unknown_trade(world)
    world.exchange.book_pnl(close_record(QTY * 3, pnl="777"))

    report = await world.run()

    assert (world.status(trade_id), report.closed) == (S.UNKNOWN, 0)
    assert "realized_pnl" not in world.journal.fields(trade_id)
    assert [n.severity for n in report.notes] == ["critical"]


@pytest.mark.parametrize("status", ["cancelled", "rejected"])
async def test_a_manual_close_does_not_close_an_unknown_trade_whose_entry_died_unfilled(
    world: World, status: OrderStatus
) -> None:
    trade_id = unknown_trade(world)
    entry_filled(world, trade_id, qty=Decimal(0), status=status)
    world.exchange.book_pnl(close_record(QTY))

    await world.run()

    assert world.status(trade_id) is S.UNKNOWN


async def test_a_manual_position_with_a_stop_does_not_open_an_unknown_trade(world: World) -> None:
    trade_id = unknown_trade(world)
    await world.exchange.place_entry(entry(uuid.uuid4()))  # an order that is not ours

    report = await world.run()

    assert world.status(trade_id) is S.UNKNOWN
    assert [n.severity for n in report.notes] == ["critical"]


async def test_an_unknown_trade_that_filled_in_part_is_closed_by_its_filled_qty(
    world: World,
) -> None:
    trade_id = unknown_trade(world)
    entry_filled(world, trade_id, qty=QTY / 5, status="cancelled")
    world.exchange.book_pnl(close_record(QTY / 5, pnl="-4"))

    await world.run()

    assert world.status(trade_id) is S.CLOSED


@pytest.mark.parametrize("flat", [True, False])
async def test_a_failing_entry_lookup_leaves_only_that_trade_for_later(
    world: World, *, flat: bool
) -> None:
    trade_id = unknown_trade(world)
    if flat:
        world.exchange.book_pnl(close_record(QTY))
    else:
        await land(world, trade_id)
    other = open_trade(world, symbol="ETHUSDT")
    world.exchange.book_pnl(replace(close_record(QTY), symbol="ETHUSDT"))
    world.probe.fail_find = True

    report = await world.run()

    assert world.status(trade_id) is S.UNKNOWN
    assert (world.status(other), report.closed) == (S.CLOSED, 1)


async def test_unknown_trade_stays_unknown_when_closed_pnl_covers_only_part(world: World) -> None:
    trade_id = unknown_trade(world)
    entry_filled(world, trade_id)
    world.exchange.book_pnl(close_record(QTY / 2))

    report = await world.run()

    assert world.status(trade_id) is S.UNKNOWN
    assert [n.severity for n in report.notes] == ["critical"]  # the reminder goes on


async def test_unknown_trade_with_a_protected_position_becomes_open(world: World) -> None:
    trade_id = unknown_trade(world)
    await land(world, trade_id)

    report = await world.run()

    assert world.status(trade_id) is S.OPEN
    assert world.journal.fields(trade_id)["entry_price"] == PRICE
    assert [n.severity for n in report.notes] == ["info"]


async def test_unknown_trade_reopened_under_another_stop_warns(world: World) -> None:
    trade_id = unknown_trade(world)
    await land(world, trade_id, stop_loss=Decimal(98000))

    report = await world.run()

    assert world.status(trade_id) is S.OPEN
    (note,) = report.notes
    assert (note.severity, "98000" in note.title) == ("warning", True)


async def test_unknown_trade_whose_position_has_no_stop_stays_unknown(world: World) -> None:
    trade_id = unknown_trade(world)
    world.exchange.drop_stop_loss_on_next_fill()
    await land(world, trade_id)

    await world.run()

    assert world.status(trade_id) is S.UNKNOWN


async def test_unknown_trade_is_not_opened_by_a_position_on_the_other_side(world: World) -> None:
    trade_id = unknown_trade(world)
    await land(world, trade_id, side=Side.SELL)

    await world.run()

    assert world.status(trade_id) is S.UNKNOWN


async def test_unknown_trade_stays_unknown_when_the_close_history_errors(world: World) -> None:
    trade_id = unknown_trade(world)
    entry_filled(world, trade_id)
    world.exchange.book_pnl(close_record(QTY))
    world.probe.fail_pnl = {SYMBOL}

    await world.run()

    assert world.status(trade_id) is S.UNKNOWN


# --- code review C13, C15: book the whole close, at the real entry price ------------------------
def open_trade(world: World, *, symbol: str = SYMBOL, qty: Decimal = QTY) -> uuid.UUID:
    trade_id = uuid.uuid4()
    return world.journal.seed(
        S.OPEN,
        signal=stored_signal(symbol=symbol),
        client_order_id=entry_client_order_id(trade_id),
        opened_at=NOW - timedelta(hours=1),
        qty=qty,
    )


async def test_sync_waits_until_closed_pnl_covers_the_whole_trade(world: World) -> None:
    trade_id = open_trade(world)
    world.exchange.book_pnl(close_record(QTY / 5, pnl="-10"))

    first = await world.run()
    status_after_first = world.status(trade_id)
    world.exchange.book_pnl(close_record(QTY * 4 / 5, pnl="-40"))
    second = await world.run()

    assert (first.closed, status_after_first) == (0, S.OPEN)
    assert (second.closed, world.status(trade_id)) == (1, S.CLOSED)
    assert world.journal.fields(trade_id)["realized_pnl"] == Decimal(-50)


async def test_a_partly_filled_entry_is_booked_when_its_filled_qty_is_closed(
    world: World,
) -> None:
    # A market order may fill in part and cancel the rest: the planned qty never shows up.
    trade_id = open_trade(world)
    link = str(world.journal.fields(trade_id)["client_order_id"])
    world.exchange._orders[link] = PlacedOrder(
        client_order_id=link,
        exchange_order_id="partial",
        status="cancelled",
        filled_qty=QTY / 5,
        avg_price=PRICE,
    )
    world.exchange.book_pnl(close_record(QTY / 5, pnl="-10"))

    await world.run()

    assert world.status(trade_id) is S.CLOSED


async def test_an_open_trade_flat_for_long_without_a_full_close_record_is_reported_hourly(
    world: World,
) -> None:
    trade_id = open_trade(world)

    report = await world.run()

    assert world.status(trade_id) is S.OPEN
    assert [n.severity for n in report.notes] == ["warning"]


async def test_booking_a_close_corrects_the_entry_price_from_the_exchange(world: World) -> None:
    trade_id = open_trade(world)
    world.exchange.book_pnl(close_record(QTY, entry_price="100250"))

    await world.run()

    assert world.journal.fields(trade_id)["entry_price"] == Decimal(100250)


# --- code review C7: one symbol's failing history does not abort the run ------------------------
async def test_a_failing_close_history_keeps_the_other_notes_and_the_kill_restart(
    world: World,
) -> None:
    naked = old_placing(world)
    world.exchange.drop_stop_loss_on_next_fill()
    await land(world, naked)
    world.probe.close_answer = PlacedOrder(  # the close dies: a position is left while halted
        client_order_id=close_client_order_id(naked),
        exchange_order_id="x-dead",
        status="cancelled",
        filled_qty=Decimal(0),
        avg_price=None,
    )
    eth = open_trade(world, symbol="ETHUSDT")
    world.probe.fail_pnl = {"ETHUSDT"}
    world.journal.halted = True

    report = await world.run()

    assert any("thiếu SL" in n.title for n in report.notes)
    assert world.starter.started == [world.journal.halt_id]
    assert world.status(eth) is S.OPEN


# --- code review C4: the day starts at Vietnamese midnight ---------------------------------------
async def test_first_sync_after_midnight_fixes_the_start_equity_of_the_vietnamese_day() -> None:
    world = World(now=datetime(2026, 12, 22, 16, 59, tzinfo=UTC))  # 23:59 on the 22nd in Vietnam
    await world.run()
    world.now = datetime(2026, 12, 22, 17, 0, tzinfo=UTC)  # 00:00 on the 23rd
    world.exchange.cash = Decimal(9900)
    await world.run()
    world.now += timedelta(hours=10)
    world.exchange.cash = Decimal(9400)
    await world.run()

    assert world.journal.day_starts == {
        date(2026, 12, 22): Decimal(10000),
        date(2026, 12, 23): Decimal(9900),
    }
