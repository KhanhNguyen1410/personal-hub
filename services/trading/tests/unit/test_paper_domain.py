"""The simulation rules of ADR-019, with numbers that can be worked out on paper."""

import uuid
from collections.abc import Sequence
from dataclasses import replace
from datetime import UTC, datetime, timedelta
from decimal import Decimal
from itertools import pairwise
from pathlib import Path

import pytest
from builders import instrument, limits
from hypothesis import given
from hypothesis import strategies as st

from trading.adapters.candles_csv import read_candles_csv
from trading.domain.backtest import BacktestConfig, run_backtest
from trading.domain.errors import ExchangeRejected
from trading.domain.market import AccountBalance, Candle, EntryOrder, Side, Signal
from trading.domain.paper import (
    LEVEL_PASSED_CODE,
    MINUTE,
    NO_MARGIN_CODE,
    POSITION_OPEN_CODE,
    PaperAccount,
    PaperExit,
    PaperPosition,
    balance,
    check_entry,
    close_fill,
    entry_fill,
    find_exit,
    first_checked_minute,
    net_pnl,
    round_trip_fees,
)
from trading.domain.sizing import round_stop, round_target
from trading.domain.strategies import STRATEGIES, Strategy

SLIPPAGE = Decimal("0.0002")
FEE = Decimal("0.00055")
OPENED = datetime(2026, 12, 23, 12, 0, 30, tzinfo=UTC)


def position(side: Side = Side.BUY, *, symbol: str = "BTCUSDT", qty: str = "2") -> PaperPosition:
    """Entry 100; long 90/120, short 110/80."""
    stop, target = (90, 120) if side is Side.BUY else (110, 80)
    return PaperPosition(
        id=uuid.uuid4(),
        symbol=symbol,
        side=side,
        qty=Decimal(qty),
        entry_price=Decimal(100),
        stop_loss=Decimal(stop),
        take_profit=Decimal(target),
        leverage=2,
        opened_at=OPENED,
        checked_until=first_checked_minute(OPENED),
    )


def order(side: Side = Side.BUY, *, qty: str = "2") -> EntryOrder:
    stop, target = (90, 120) if side is Side.BUY else (110, 80)
    return EntryOrder(
        symbol="BTCUSDT",
        side=side,
        qty=Decimal(qty),
        stop_loss=Decimal(stop),
        take_profit=Decimal(target),
        client_order_id="hub1",
    )


def test_slippage_is_always_against_us() -> None:
    last = Decimal(10000)

    assert entry_fill(Side.BUY, last, SLIPPAGE) == Decimal(10002)
    assert entry_fill(Side.SELL, last, SLIPPAGE) == Decimal(9998)
    assert close_fill(Side.BUY, last, SLIPPAGE) == Decimal(9998)
    assert close_fill(Side.SELL, last, SLIPPAGE) == Decimal(10002)


@pytest.mark.parametrize(
    ("side", "exit_price", "expected"),
    [
        (Side.BUY, "110", Decimal(20) - Decimal("0.231")),
        (Side.BUY, "90", Decimal(-20) - Decimal("0.209")),
        (Side.SELL, "90", Decimal(20) - Decimal("0.209")),
        (Side.SELL, "110", Decimal(-20) - Decimal("0.231")),
    ],
)
def test_net_pnl_takes_the_fee_of_both_legs_once(
    side: Side, exit_price: str, expected: Decimal
) -> None:
    held = position(side)

    assert net_pnl(held, Decimal(exit_price), FEE) == expected
    assert round_trip_fees(held, Decimal(exit_price), FEE) == (
        (100 + Decimal(exit_price)) * 2 * FEE
    )


def test_balance_marks_to_market_and_holds_the_margin_back() -> None:
    account = PaperAccount(
        cash=Decimal(1000),
        positions=(position(), position(Side.SELL, symbol="ETHUSDT", qty="1")),
    )

    got = balance(account, {"BTCUSDT": Decimal(105), "ETHUSDT": Decimal(103)})

    # +10 on the long, -3 on the short; margin 100*2/2 + 100*1/2.
    assert got == AccountBalance(equity=Decimal(1007), available=Decimal(850))


def test_an_affordable_entry_passes() -> None:
    account = PaperAccount(cash=Decimal(100), positions=())

    check_entry(account, order(), fill=Decimal(100), leverage=2)  # margin is exactly 100


@pytest.mark.parametrize("side", list(Side))
def test_a_second_position_on_the_pair_is_refused(side: Side) -> None:
    account = PaperAccount(cash=Decimal(10000), positions=(position(side),))

    with pytest.raises(ExchangeRejected) as caught:
        check_entry(account, order(), fill=Decimal(100), leverage=2)

    assert caught.value.code == POSITION_OPEN_CODE


@pytest.mark.parametrize(
    ("side", "fill"),
    [(Side.BUY, 90), (Side.BUY, 120), (Side.BUY, 89), (Side.SELL, 110), (Side.SELL, 80)],
)
def test_a_fill_at_or_past_a_level_is_refused(side: Side, fill: int) -> None:
    account = PaperAccount(cash=Decimal(10000), positions=())

    with pytest.raises(ExchangeRejected) as caught:
        check_entry(account, order(side), fill=Decimal(fill), leverage=2)

    assert caught.value.code == LEVEL_PASSED_CODE


def test_margin_already_held_counts_against_a_new_entry() -> None:
    other = position(symbol="ETHUSDT")  # holds 100
    account = PaperAccount(cash=Decimal("199.99"), positions=(other,))

    with pytest.raises(ExchangeRejected) as caught:
        check_entry(account, order(), fill=Decimal(100), leverage=2)

    assert caught.value.code == NO_MARGIN_CODE


@pytest.mark.parametrize("second", [0, 1, 59])
def test_the_minute_of_the_entry_is_never_checked(second: int) -> None:
    minute = OPENED.replace(second=0)

    checked = first_checked_minute(minute + timedelta(seconds=second))

    assert checked == minute + timedelta(minutes=1)


# --- finding the exit --------------------------------------------------------------------------


FLAT = ("100", "101", "99", "100")


def minute(index: int, prices: tuple[str, str, str, str] = FLAT) -> Candle:
    """The candle `index` minutes after the minute of the entry: open, high, low, close."""
    open_, high, low, close = map(Decimal, prices)
    return Candle(
        symbol="BTCUSDT",
        open_at=OPENED.replace(second=0) + index * MINUTE,
        open=open_,
        high=high,
        low=low,
        close=close,
        volume=Decimal(1),
    )


# Long: stop 90, target 120. Short: stop 110, target 80.
@pytest.mark.parametrize(
    ("side", "touch", "price", "reason"),
    [
        pytest.param(Side.BUY, ("100", "101", "89", "95"), "90", "stop_loss", id="long-stop"),
        pytest.param(Side.SELL, ("100", "111", "99", "105"), "110", "stop_loss", id="short-stop"),
        pytest.param(Side.BUY, ("100", "121", "99", "115"), "120", "take_profit", id="long-tp"),
        pytest.param(Side.SELL, ("100", "101", "79", "85"), "80", "take_profit", id="short-tp"),
        pytest.param(Side.BUY, ("100", "121", "89", "100"), "90", "stop_loss", id="long-both"),
        pytest.param(Side.SELL, ("100", "111", "79", "100"), "110", "stop_loss", id="short-both"),
        pytest.param(Side.BUY, ("85", "88", "84", "86"), "85", "stop_loss", id="long-gap-stop"),
        pytest.param(Side.SELL, ("115", "116", "112", "113"), "115", "stop_loss", id="short-gap"),
        pytest.param(Side.BUY, ("125", "126", "124", "125"), "120", "take_profit", id="long-jump"),
        pytest.param(Side.SELL, ("75", "76", "74", "75"), "80", "take_profit", id="short-jump"),
        pytest.param(Side.BUY, ("100", "101", "90", "95"), "90", "stop_loss", id="long-stop-exact"),
        pytest.param(Side.SELL, ("100", "110", "99", "99"), "110", "stop_loss", id="short-exact"),
        pytest.param(
            Side.BUY, ("100", "120", "99", "99"), "120", "take_profit", id="long-tp-exact"
        ),
        pytest.param(Side.SELL, ("100", "101", "80", "99"), "80", "take_profit", id="short-tp-ex"),
    ],
)
def test_a_touch_closes_at_the_rule_price_when_the_candle_closes(
    side: Side, touch: tuple[str, str, str, str], price: str, reason: str
) -> None:
    candles = [minute(1), minute(2, touch), minute(3)]

    got = find_exit(position(side), candles)

    at = OPENED.replace(second=0) + 3 * MINUTE  # the end of the candle that touched
    assert got == PaperExit(price=Decimal(price), reason=reason, at=at)  # type: ignore[arg-type]


@pytest.mark.parametrize("side", list(Side))
def test_no_touch_is_no_exit(side: Side) -> None:
    almost = minute(1, ("100", "109.9", "90.1", "100"))

    assert find_exit(position(side), [almost, minute(2)]) is None
    assert find_exit(position(side), []) is None


@pytest.mark.parametrize("side", list(Side))
def test_the_candle_of_the_entry_minute_is_ignored(side: Side) -> None:
    before_us = minute(0, ("100", "130", "70", "100"))

    assert find_exit(position(side), [before_us, minute(1)]) is None


def test_the_first_touch_wins_whatever_the_order_given() -> None:
    target, stop = minute(1, ("100", "121", "99", "100")), minute(2, ("100", "101", "80", "100"))

    got = find_exit(position(), [stop, target])

    assert got is not None
    assert (got.reason, got.price) == ("take_profit", Decimal(120))


prices = st.integers(min_value=85, max_value=125)


@st.composite
def walks(draw: st.DrawFn) -> list[Candle]:
    """Minutes of a random walk around a long's stop and target, jumps included."""
    rows = draw(st.lists(st.tuples(prices, prices, prices, prices), max_size=25))
    return [
        minute(i + 1, (str(o), str(max(o, h, low, c)), str(min(o, h, low, c)), str(c)))
        for i, (o, h, low, c) in enumerate(rows)
    ]


@given(
    candles=walks(),
    side=st.sampled_from(list(Side)),
    cuts=st.lists(st.integers(min_value=0, max_value=25), max_size=6),
)
def test_scanning_in_pieces_finds_what_one_scan_finds(
    candles: list[Candle], side: Side, cuts: list[int]
) -> None:
    held = position(side)
    whole = find_exit(held, candles)

    pieces = None
    bounds = [0, *sorted(cuts), len(candles)]
    for start, end in pairwise(bounds):
        piece = candles[start:end]
        pieces = find_exit(held, piece)
        if pieces is not None:
            break
        if piece:
            held = replace(held, checked_until=piece[-1].open_at + MINUTE)

    assert pieces == whole


# --- the same rules as the backtest --------------------------------------------------------------
CSV = Path(__file__).parents[1] / "fixtures" / "candles" / "BTCUSDT_15m_2026-11.csv"


class Remembering:
    """A strategy that keeps the signals it gave, by the candle they came from."""

    def __init__(self, inner: Strategy) -> None:
        self.name = inner.name
        self.required_candles = inner.required_candles
        self.signals: dict[datetime, Signal] = {}
        self._inner = inner

    def evaluate(self, candles: Sequence[Candle]) -> Signal | None:
        found = self._inner.evaluate(candles)
        if found is not None:
            self.signals[candles[-1].open_at] = found
        return found


@pytest.mark.parametrize("strategy", sorted(STRATEGIES))
def test_paper_and_backtest_agree_on_every_exit_and_pnl(strategy: str) -> None:
    candles = list(read_candles_csv(CSV))
    rules = instrument()
    config = BacktestConfig(
        limits=limits(),
        rules=rules,
        starting_equity=Decimal(10000),
        taker_fee=FEE,
        slippage=SLIPPAGE,
    )
    remembered = Remembering(STRATEGIES[strategy])
    report = run_backtest(candles, remembered, config)
    finished = [t for t in report.trades if t.exit_reason != "end_of_data"]

    assert finished
    for trade in finished:
        given_ = remembered.signals[trade.entry_at - timedelta(minutes=15)]
        held = PaperPosition(
            id=uuid.uuid4(),
            symbol="BTCUSDT",
            side=trade.side,
            qty=trade.qty,
            entry_price=trade.entry,
            stop_loss=round_stop(given_.stop_loss, trade.side, rules.tick_size),
            take_profit=round_target(given_.take_profit, trade.side, rules.tick_size),
            leverage=3,
            opened_at=trade.entry_at,
            checked_until=trade.entry_at,  # the backtest judges the fill candle too
        )
        got = find_exit(held, candles)
        assert got is not None
        assert (got.price, got.reason) == (trade.exit, trade.exit_reason)
        assert net_pnl(held, got.price, FEE) == trade.pnl
