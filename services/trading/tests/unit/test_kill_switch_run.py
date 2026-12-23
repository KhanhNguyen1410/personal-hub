"""Kill-switch worker use cases: what to close, how to close it, how to settle `placing`.

Carried item (a): symbols with a live trade OR a position are closed after `cancel_all`, and no
path places a new entry.
"""

import re
import uuid
from datetime import UTC, datetime, timedelta
from decimal import Decimal

import pytest
from builders import stored_signal
from exchange_probe import ExchangeProbe
from fake_exchange import FakeExchange
from memory_trading import MemoryTradingState

from trading.application.kill_switch import (
    CancelAllOrders,
    CloseForKill,
    ScanKillState,
    SettleKilledTrades,
)
from trading.application.sync import PLACING_ORPHAN_AFTER
from trading.domain.errors import ExchangeRejected, ExchangeUnavailable
from trading.domain.journal import TradeStatus
from trading.domain.market import EntryOrder, Side
from trading.domain.trade import entry_client_order_id, kill_close_client_order_id

BTC = "BTCUSDT"
ETH = "ETHUSDT"
NOW = datetime(2026, 12, 22, 3, 0, tzinfo=UTC)
HALT_ID = uuid.UUID("0123456789abcdef0123456789abcdef")
S = TradeStatus
OLD = PLACING_ORPHAN_AFTER + timedelta(seconds=1)
YOUNG = PLACING_ORPHAN_AFTER - timedelta(seconds=1)


def entry(symbol: str, trade_id: uuid.UUID) -> EntryOrder:
    return EntryOrder(
        symbol=symbol,
        side=Side.BUY,
        qty=Decimal("0.5") if symbol == ETH else Decimal("0.05"),
        stop_loss=Decimal(90),
        take_profit=Decimal(200),
        client_order_id=entry_client_order_id(trade_id),
    )


class World:
    def __init__(self) -> None:
        self.exchange = FakeExchange(clock=lambda: NOW)
        self.exchange.set_price(BTC, Decimal(100))
        self.exchange.set_price(ETH, Decimal(100))
        self.probe = ExchangeProbe(self.exchange)
        self.journal = MemoryTradingState()

    def trade(self, status: TradeStatus, symbol: str = BTC, *, age: timedelta = OLD) -> uuid.UUID:
        trade_id = uuid.uuid4()
        return self.journal.seed(
            status,
            signal=stored_signal(symbol=symbol),
            client_order_id=entry_client_order_id(trade_id),
            opened_at=NOW - age,
        )

    async def land(self, trade_id: uuid.UUID, symbol: str = BTC) -> None:
        refs = await self.journal.live_trades()
        ref = next(r for r in refs if r.id == trade_id)
        assert ref.client_order_id is not None
        await self.exchange.place_entry(entry(symbol, uuid.UUID(ref.client_order_id)))

    def scan(self) -> ScanKillState:
        return ScanKillState(exchange=self.probe, journal=self.journal)

    def close(self) -> CloseForKill:
        return CloseForKill(orders=self.probe)

    def settle(self) -> SettleKilledTrades:
        return SettleKilledTrades(orders=self.probe, journal=self.journal, clock=lambda: NOW)


@pytest.fixture
def world() -> World:
    return World()


# --- the id of a kill-switch close -----------------------------------------------------------
RUN = "deadbeef"


def test_kill_close_id_is_halt_run_symbol_and_attempt() -> None:
    # "k" + 12 hex of the halt + 8 hex of this workflow run + symbol without punctuation or SWAP
    # + attempt digit: 1 + 12 + 8 + 7 + 1 = 29 characters.
    btc = kill_close_client_order_id(HALT_ID, BTC, run=RUN, attempt=1)
    eth = kill_close_client_order_id(HALT_ID, ETH, run=RUN, attempt=2)

    assert btc == "k0123456789abdeadbeefBTCUSDT1"
    assert eth == "k0123456789abdeadbeefETHUSDT2"


def test_kill_close_ids_never_repeat_across_attempts_symbols_or_runs() -> None:
    # A second kill run for the same halt (the API called again after "not clean") must not reuse
    # an id: the exchange would refuse it, or a lookup would find the first run's filled close.
    ids = {
        kill_close_client_order_id(HALT_ID, symbol, run=run, attempt=attempt)
        for symbol in (BTC, ETH)
        for run in ("deadbeef", "cafebabe")
        for attempt in (1, 2, 3)
    }

    assert len(ids) == 12


def test_kill_close_id_is_valid_for_the_exchange_and_never_an_entry_or_emergency_id() -> None:
    value = kill_close_client_order_id(HALT_ID, BTC, run=RUN, attempt=3)

    assert value.isalnum()
    assert value.isascii()
    assert 1 <= len(value) <= 32
    assert value[0] == "k"


# Too long, with punctuation, or not ASCII: names that do not fit as they are (code review C6).
ODD_SYMBOLS = (
    "1000PEPEUSDT",
    "1000BONKUSDT",
    "BTCUSDT-26DEC25",
    "BTC-USDT",
    "币安人生USDT",
    "龙虾USDT",
)


def test_kill_close_id_of_any_symbol_is_valid_and_distinct() -> None:
    symbols = (BTC, ETH, *ODD_SYMBOLS)
    ids = {
        kill_close_client_order_id(HALT_ID, symbol, run=RUN, attempt=attempt)
        for symbol in symbols
        for attempt in (1, 2, 3)
    }

    assert len(ids) == len(symbols) * 3
    assert all(re.fullmatch(r"k[A-Za-z0-9]{1,31}", i) for i in ids)


def test_kill_close_id_of_a_long_symbol_is_deterministic() -> None:
    first = kill_close_client_order_id(HALT_ID, "1000PEPEUSDT", run=RUN, attempt=1)
    again = kill_close_client_order_id(HALT_ID, "1000PEPEUSDT", run=RUN, attempt=1)

    assert first == again


# --- what to close ----------------------------------------------------------------------------
async def test_scan_is_clean_when_there_is_no_position_and_no_order_in_flight(world: World) -> None:
    world.trade(S.AWAITING_APPROVAL)  # no order exists for it, the workflow will stop at recheck

    state = await world.scan()()

    assert (state.clean, state.symbols) == (True, ())


async def test_scan_names_every_symbol_with_a_position(world: World) -> None:
    await world.exchange.place_entry(entry(BTC, uuid.uuid4()))
    await world.exchange.place_entry(entry(ETH, uuid.uuid4()))

    state = await world.scan()()

    assert (state.clean, sorted(state.symbols)) == (False, [BTC, ETH])


@pytest.mark.parametrize("status", [S.PLACING, S.OPEN, S.UNKNOWN])
async def test_scan_names_the_symbol_of_a_live_trade_even_without_a_position(
    world: World, status: TradeStatus
) -> None:
    world.trade(status, ETH)

    state = await world.scan()()

    assert state.symbols == (ETH,)


async def test_scan_lists_a_symbol_once_when_it_has_a_trade_and_a_position(world: World) -> None:
    trade_id = world.trade(S.OPEN)
    await world.land(trade_id)

    state = await world.scan()()

    assert state.symbols == (BTC,)


async def test_scan_is_not_clean_while_an_order_may_still_land(world: World) -> None:
    world.trade(S.PLACING)

    state = await world.scan()()

    assert state.clean is False


async def test_scan_is_clean_when_only_an_unknown_trade_is_left_for_a_human(world: World) -> None:
    world.trade(S.UNKNOWN)

    state = await world.scan()()

    assert state.clean is True  # nothing more the workflow can do; release stays blocked by it
    assert state.symbols == (BTC,)


# --- closing ----------------------------------------------------------------------------------
async def test_close_for_kill_closes_the_whole_position_with_the_kill_id(world: World) -> None:
    await world.exchange.place_entry(entry(BTC, uuid.uuid4()))

    order = await world.close()(HALT_ID, BTC, RUN, 1)

    assert order is not None
    assert order.client_order_id == kill_close_client_order_id(HALT_ID, BTC, run=RUN, attempt=1)
    assert await world.exchange.positions() == []


async def test_close_for_kill_returns_none_when_there_is_no_position(world: World) -> None:
    assert await world.close()(HALT_ID, BTC, RUN, 1) is None


async def test_close_for_kill_lets_other_exchange_refusals_through(world: World) -> None:
    world.exchange.fail_next_place(with_=ExchangeRejected, code="51000")

    with pytest.raises(ExchangeRejected):
        await world.close()(HALT_ID, BTC, RUN, 1)


# --- cancelling -------------------------------------------------------------------------------
async def test_cancel_all_returns_how_many_orders_went_and_keeps_position_stops(
    world: World,
) -> None:
    await world.exchange.place_entry(entry(BTC, uuid.uuid4()))  # carries a stop-loss and a target
    world.exchange.rest_orders(2)

    assert await CancelAllOrders(orders=world.probe)() == 2
    [position] = await world.exchange.positions()
    assert position.stop_loss == Decimal(90)


async def test_cancel_all_raises_when_the_exchange_cannot_cancel_everything(world: World) -> None:
    world.probe.fail_cancel_all = True

    with pytest.raises(ExchangeUnavailable):
        await CancelAllOrders(orders=world.probe)()


# --- settling `placing` trades ----------------------------------------------------------------
async def test_settle_opens_a_placing_trade_whose_entry_landed(world: World) -> None:
    trade_id = world.trade(S.PLACING)
    await world.land(trade_id)

    await world.settle()()

    assert world.journal.status(trade_id) is S.OPEN  # the sync books its close with the pnl


async def test_settle_fails_a_placing_trade_whose_order_died_unfilled(world: World) -> None:
    trade_id = world.trade(S.PLACING)
    world.exchange.answer_next_place_with_status("cancelled")
    await world.land(trade_id)

    await world.settle()()

    assert world.journal.status(trade_id) is S.FAILED


async def test_settle_leaves_a_placing_trade_the_exchange_does_not_know_yet(world: World) -> None:
    trade_id = world.trade(S.PLACING)

    remaining = await world.settle()()

    assert world.journal.status(trade_id) is S.PLACING
    assert remaining == 1  # the sync's orphan sweep, not a guess, decides it later


async def test_settle_leaves_a_placing_trade_when_the_exchange_cannot_answer(world: World) -> None:
    trade_id = world.trade(S.PLACING)
    world.probe.fail_find = True

    remaining = await world.settle()()

    assert (world.journal.status(trade_id), remaining) == (S.PLACING, 1)


async def test_settle_only_reads_a_placing_trade_its_workflow_may_still_be_running(
    world: World,
) -> None:
    # The trade workflow is the one writer of a young `placing` trade (mark_open / mark_failed /
    # mark_unknown). If the kill switch wrote first, that workflow would meet InvalidTransition.
    landed = world.trade(S.PLACING, age=YOUNG)
    dead = world.trade(S.PLACING, ETH, age=YOUNG)
    await world.land(landed)
    world.exchange.answer_next_place_with_status("rejected")
    await world.land(dead, ETH)

    remaining = await world.settle()()

    assert (world.journal.status(landed), world.journal.status(dead)) == (S.PLACING, S.PLACING)
    assert remaining == 2


async def test_settle_skips_a_trade_that_moved_while_it_looked(world: World) -> None:
    trade_id = world.trade(S.PLACING)
    await world.land(trade_id)

    async def workflow_gets_there_first() -> None:
        world.journal.trades[trade_id].status = S.OPEN

    world.probe.on_find = workflow_gets_there_first

    await world.settle()()  # no InvalidTransition

    assert world.journal.status(trade_id) is S.OPEN


async def test_settle_does_not_touch_open_or_unknown_trades(world: World) -> None:
    open_id = world.trade(S.OPEN, ETH)
    unknown_id = world.trade(S.UNKNOWN, BTC)

    await world.settle()()

    assert (world.journal.status(open_id), world.journal.status(unknown_id)) == (S.OPEN, S.UNKNOWN)


async def test_no_kill_switch_use_case_ever_places_an_entry(world: World) -> None:
    trade_id = world.trade(S.PLACING)
    await world.land(trade_id)
    placed = world.probe.calls["place_entry"]

    await world.scan()()
    await world.close()(HALT_ID, BTC, RUN, 1)
    await world.settle()()
    await CancelAllOrders(orders=world.probe)()

    assert world.probe.calls["place_entry"] == placed == 0
