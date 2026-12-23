"""The simulation rules of ADR-019, with numbers that can be worked out on paper."""

import uuid
from datetime import UTC, datetime, timedelta
from decimal import Decimal

import pytest

from trading.domain.errors import ExchangeRejected
from trading.domain.market import AccountBalance, EntryOrder, Side
from trading.domain.paper import (
    LEVEL_PASSED_CODE,
    NO_MARGIN_CODE,
    POSITION_OPEN_CODE,
    PaperAccount,
    PaperPosition,
    balance,
    check_entry,
    close_fill,
    entry_fill,
    first_checked_minute,
    net_pnl,
    round_trip_fees,
)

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
