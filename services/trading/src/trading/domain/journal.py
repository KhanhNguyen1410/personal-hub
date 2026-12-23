"""The trade journal's vocabulary: lifecycle statuses, the records read back, account snapshot."""

import uuid
from collections.abc import Mapping
from dataclasses import dataclass
from datetime import datetime
from decimal import Decimal
from enum import StrEnum
from types import MappingProxyType
from typing import Final

from trading.domain.market import Position, Side


class TradeStatus(StrEnum):
    REJECTED_BY_RISK = "rejected_by_risk"
    AWAITING_APPROVAL = "awaiting_approval"
    DECLINED = "declined"
    CANCELLED_STALE = "cancelled_stale"
    PLACING = "placing"
    OPEN = "open"
    CLOSED = "closed"
    FAILED = "failed"
    UNKNOWN = "unknown"


S = TradeStatus


def plain(value: Decimal) -> str:
    """`Decimal` as a plain string (`10000`, never `1E+4`): asyncpg returns trailing zeros as an
    exponent, which would reach the Hub as `"1E+4"`."""
    return format(value, "f")


# WATCH: bảng này và `uq_trades_live_symbol` ở migration 0002 phải khớp nhau: trạng thái "sống" là
# trạng thái còn giữ chỗ của cặp tiền. Thêm một trạng thái sống mà quên index là hai lệnh một cặp.
LIVE_STATUSES: Final = frozenset({S.AWAITING_APPROVAL, S.PLACING, S.OPEN, S.UNKNOWN})
# Statuses that mean an order was sent and no final answer exists yet: release must wait.
ORDER_IN_FLIGHT_STATUSES: Final = frozenset({S.PLACING, S.OPEN, S.UNKNOWN})
# A trade counts against the daily limit once an order was (or may have been) sent.
COUNTED_STATUSES: Final = frozenset({S.PLACING, S.OPEN, S.CLOSED, S.UNKNOWN})

# Plan decision #12. `rejected_by_risk` is only ever a new row or the end of an approval wait.
_TRANSITIONS: Final[Mapping[TradeStatus, frozenset[TradeStatus]]] = MappingProxyType(
    {
        S.AWAITING_APPROVAL: frozenset(
            {S.DECLINED, S.CANCELLED_STALE, S.REJECTED_BY_RISK, S.PLACING}
        ),
        S.PLACING: frozenset({S.OPEN, S.FAILED, S.UNKNOWN}),
        S.OPEN: frozenset({S.CLOSED, S.UNKNOWN}),
        S.UNKNOWN: frozenset({S.OPEN, S.CLOSED}),
    }
)


def can_transition(src: TradeStatus, dst: TradeStatus) -> bool:
    """Whether a trade may move from `src` to `dst`; terminal statuses move nowhere."""
    return dst in _TRANSITIONS.get(src, frozenset())


@dataclass(frozen=True, slots=True, kw_only=True)
class TradeFields:
    """Columns a transition may fill in; `None` leaves the stored value as it is."""

    qty: Decimal | None = None
    leverage: int | None = None
    client_order_id: str | None = None
    exchange_order_id: str | None = None
    approval_id: uuid.UUID | None = None
    entry_price: Decimal | None = None
    stop_loss: Decimal | None = None
    take_profit: Decimal | None = None
    reject_reason: str | None = None
    realized_pnl: Decimal | None = None
    fees: Decimal | None = None
    opened_at: datetime | None = None
    closed_at: datetime | None = None


@dataclass(frozen=True, slots=True, kw_only=True)
class TradeRef:
    """What the sync needs to match a live trade with the exchange."""

    id: uuid.UUID
    symbol: str
    side: Side
    status: TradeStatus
    client_order_id: str | None
    exchange_order_id: str | None
    # `opened_at` is stamped when the trade moves to `placing`: the orphan sweep's clock and the
    # `since` of the exchange's close history. `stop_loss` is the planned (rounded) one.
    opened_at: datetime | None = None
    stop_loss: Decimal | None = None
    # The size sent at `placing`: how much closed-pnl must add up to before the trade is `closed`.
    qty: Decimal | None = None
    # When the signal row was written: the clock of the stale-approval sweep.
    created_at: datetime | None = None


@dataclass(frozen=True, slots=True, kw_only=True)
class Trade:
    id: uuid.UUID
    symbol: str
    side: Side
    strategy: str
    status: TradeStatus
    candle_open_at: datetime
    entry_price: Decimal | None
    stop_loss: Decimal | None
    take_profit: Decimal | None
    qty: Decimal | None
    leverage: int | None
    client_order_id: str | None
    exchange_order_id: str | None
    approval_id: uuid.UUID | None
    reject_reason: str | None
    realized_pnl: Decimal | None
    fees: Decimal | None
    opened_at: datetime | None
    closed_at: datetime | None
    created_at: datetime


@dataclass(frozen=True, slots=True, kw_only=True)
class TradeEvent:
    at: datetime
    kind: str
    detail: Mapping[str, str]


@dataclass(frozen=True, slots=True, kw_only=True)
class TradeDetail:
    trade: Trade
    events: tuple[TradeEvent, ...]


@dataclass(frozen=True, slots=True, kw_only=True)
class HaltState:
    halted: bool
    halt_id: uuid.UUID | None
    halted_at: datetime | None
    halted_by: str | None
    released_at: datetime | None


@dataclass(frozen=True, slots=True, kw_only=True)
class AccountSnapshot:
    """The account as the last sync saw it; the API shows this instead of calling the exchange."""

    taken_at: datetime
    equity: Decimal
    available: Decimal
    positions: tuple[Position, ...]
