"""The paper account's rules (ADR-019): fills, fees, margin. Pure; no I/O."""

import uuid
from collections.abc import Iterable, Mapping
from dataclasses import dataclass
from datetime import datetime, timedelta
from decimal import Decimal
from typing import Final, Literal

from trading.domain.errors import ExchangeRejected
from trading.domain.market import AccountBalance, Candle, EntryOrder, PlacedOrder, Position, Side

ExitReason = Literal["stop_loss", "take_profit", "manual"]

# `code` of the refusals; the margin one is Bybit's own.
NO_MARGIN_CODE: Final = "110007"
POSITION_OPEN_CODE: Final = "position_open"
LEVEL_PASSED_CODE: Final = "level_passed"
# What the API answers as `environment`.
ENVIRONMENT: Final = "paper"
MINUTE: Final = timedelta(minutes=1)


@dataclass(frozen=True, slots=True, kw_only=True)
class PaperPosition:
    """An open simulated position; candles before `checked_until` were already looked at."""

    id: uuid.UUID
    symbol: str
    side: Side
    qty: Decimal
    entry_price: Decimal
    stop_loss: Decimal
    take_profit: Decimal
    leverage: int
    opened_at: datetime
    checked_until: datetime


@dataclass(frozen=True, slots=True, kw_only=True)
class PaperAccount:
    """`cash` changes only when a position closes."""

    cash: Decimal
    positions: tuple[PaperPosition, ...]


@dataclass(frozen=True, slots=True, kw_only=True)
class PaperExit:
    price: Decimal
    reason: ExitReason
    at: datetime


@dataclass(frozen=True, slots=True, kw_only=True)
class PaperClose:
    """What closing a position books; `pnl` is net of `fees`."""

    exit: PaperExit
    fees: Decimal
    pnl: Decimal


def _direction(side: Side) -> int:
    return 1 if side is Side.BUY else -1


def entry_fill(side: Side, last_price: Decimal, slippage: Decimal) -> Decimal:
    """Slippage is always against us: a buy pays more, a sell gets less."""
    return last_price * (1 + _direction(side) * slippage)


def close_fill(side: Side, last_price: Decimal, slippage: Decimal) -> Decimal:
    """The fill that closes a position of `side`: an order the other way."""
    return last_price * (1 - _direction(side) * slippage)


def first_checked_minute(opened_at: datetime) -> datetime:
    """Open time of the first candle a new position is judged by: the minute after the entry."""
    # WATCH: nến của phút vào lệnh gồm cả giá TRƯỚC lúc vào; xét nó là bịa ra cú chạm chưa từng có.
    return opened_at.replace(second=0, microsecond=0) + MINUTE


def unrealized_pnl(position: PaperPosition, price: Decimal) -> Decimal:
    moved = _direction(position.side) * (price - position.entry_price) * position.qty
    return moved + 0  # a short that did not move would be `-0`


def round_trip_fees(position: PaperPosition, exit_price: Decimal, taker_fee: Decimal) -> Decimal:
    return (position.entry_price + exit_price) * position.qty * taker_fee


def net_pnl(position: PaperPosition, exit_price: Decimal, taker_fee: Decimal) -> Decimal:
    return unrealized_pnl(position, exit_price) - round_trip_fees(position, exit_price, taker_fee)


def book(position: PaperPosition, exit_: PaperExit, taker_fee: Decimal) -> PaperClose:
    return PaperClose(
        exit=exit_,
        fees=round_trip_fees(position, exit_.price, taker_fee),
        pnl=net_pnl(position, exit_.price, taker_fee),
    )


def find_exit(position: PaperPosition, candles: Iterable[Candle]) -> PaperExit | None:
    """Where the first closed candle that touches the stop or the target closes the position.

    Candles that opened before `checked_until` are ignored. Without a touch: None, and every
    candle given has been looked at.
    """
    for candle in sorted(candles, key=lambda c: c.open_at):
        if candle.open_at < position.checked_until:
            continue
        touched = _touch(position, candle)
        if touched is not None:
            price, reason = touched
            return PaperExit(price=price, reason=reason, at=candle.open_at + MINUTE)
    return None


def _touch(position: PaperPosition, candle: Candle) -> tuple[Decimal, ExitReason] | None:
    stop, target = position.stop_loss, position.take_profit
    long = position.side is Side.BUY
    # WATCH: chạm cả hai trong một nến thì tính SL (không biết thứ tự bên trong nến), như backtest.
    if candle.low <= stop if long else candle.high >= stop:
        # The market opened past the stop: nobody could have sold at the stop any more.
        return (min if long else max)(stop, candle.open), "stop_loss"
    if candle.high >= target if long else candle.low <= target:
        return target, "take_profit"
    return None


def _margin(price: Decimal, qty: Decimal, leverage: int) -> Decimal:
    return price * qty / leverage


def _available(account: PaperAccount) -> Decimal:
    held = (_margin(p.entry_price, p.qty, p.leverage) for p in account.positions)
    return account.cash - sum(held, Decimal(0))


def balance(account: PaperAccount, prices: Mapping[str, Decimal]) -> AccountBalance:
    unrealized = (unrealized_pnl(p, prices[p.symbol]) for p in account.positions)
    return AccountBalance(
        equity=account.cash + sum(unrealized, Decimal(0)), available=_available(account)
    )


def check_entry(account: PaperAccount, order: EntryOrder, *, fill: Decimal, leverage: int) -> None:
    """Refuse an entry the account cannot take.

    Raises:
        ExchangeRejected: the pair has a position, `fill` is already at or past the stop or the
            target, or the margin is larger than what is available.
    """
    if any(p.symbol == order.symbol for p in account.positions):
        msg = f"{order.symbol} already has a position"
        raise ExchangeRejected(msg, code=POSITION_OPEN_CODE)
    low, high = sorted((order.stop_loss, order.take_profit))
    if not low < fill < high:
        msg = f"fill {fill} is not between {low} and {high}"
        raise ExchangeRejected(msg, code=LEVEL_PASSED_CODE)
    needed, available = _margin(fill, order.qty, leverage), _available(account)
    if needed > available:
        msg = f"margin {needed} exceeds the available {available}"
        raise ExchangeRejected(msg, code=NO_MARGIN_CODE)


def filled_order(client_order_id: str, qty: Decimal, price: Decimal) -> PlacedOrder:
    """Market orders fill at once and in full, so every order looks like this."""
    return PlacedOrder(
        client_order_id=client_order_id,
        exchange_order_id=f"paper-{client_order_id}",
        status="filled",
        filled_qty=qty,
        avg_price=price,
    )


def to_position(position: PaperPosition, mark_price: Decimal) -> Position:
    return Position(
        symbol=position.symbol,
        side=position.side,
        size=position.qty,
        entry_price=position.entry_price,
        mark_price=mark_price,
        stop_loss=position.stop_loss,
        take_profit=position.take_profit,
        unrealized_pnl=unrealized_pnl(position, mark_price),
    )
