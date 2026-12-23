"""Risk gate (spec §4.1): pure checks run at signal time and again just before the order."""

from dataclasses import dataclass
from decimal import Decimal
from enum import StrEnum

from trading.domain.errors import SizeBelowMinimum
from trading.domain.market import InstrumentRules, Side, Signal
from trading.domain.sizing import RiskLimits, per_unit_risk, position_size, round_stop, round_target

__all__ = [
    "OrderPlan",
    "RejectReason",
    "Rejected",
    "RiskContext",
    "RiskLimits",
    "evaluate_risk",
    "recheck_before_order",
]


class RejectReason(StrEnum):
    HALTED = "halted"
    DAILY_LOSS_LIMIT = "daily_loss_limit"
    DAILY_TRADE_LIMIT = "daily_trade_limit"
    POSITION_OPEN = "position_open"
    INVALID_STOP = "invalid_stop"
    SIZE_BELOW_MINIMUM = "size_below_minimum"
    STALE_PRICE = "stale_price"
    STOP_ALREADY_HIT = "stop_already_hit"


@dataclass(frozen=True, slots=True, kw_only=True)
class RiskContext:
    """Account state the gate decides on.

    `open_symbols` holds pairs with a position on the exchange only: a trade awaiting approval is
    not in it, so the second pass never blocks its own trade. `trades_today` counts placed trades
    of the business day, not the one being checked.
    """

    equity: Decimal
    day_start_equity: Decimal
    trades_today: int
    open_symbols: frozenset[str]
    halted: bool


@dataclass(frozen=True, slots=True, kw_only=True)
class OrderPlan:
    """What may be sent: prices already on the tick grid, `qty` on the qty grid."""

    symbol: str
    side: Side
    qty: Decimal
    leverage: int
    entry_reference: Decimal
    stop_loss: Decimal
    take_profit: Decimal
    risk_amount: Decimal


@dataclass(frozen=True, slots=True, kw_only=True)
class Rejected:
    reason: RejectReason
    detail: str


def _account_breach(symbol: str, context: RiskContext, limits: RiskLimits) -> Rejected | None:
    if context.halted:
        return Rejected(reason=RejectReason.HALTED, detail="kill switch is on")
    # WATCH: equity gồm cả lỗ chưa chốt (unrealized), nên vị thế đang lỗ cũng tính vào lỗ ngày.
    # Chạm đúng giới hạn (≥, không phải >) là bị chặn.
    loss = context.day_start_equity - context.equity
    allowed = limits.max_daily_loss * context.day_start_equity
    if loss >= allowed:
        return Rejected(
            reason=RejectReason.DAILY_LOSS_LIMIT, detail=f"daily loss {loss} >= {allowed}"
        )
    # WATCH: trades_today đọc KHÔNG dưới khoá: hai lệnh khác cặp duyệt cùng lúc có thể cùng thấy
    # 4/5 và cùng qua, thành 6 lệnh/ngày. Chấp nhận: mỗi lệnh vẫn ≤ 1% rủi ro và lỗ ngày vẫn chặn;
    # muốn chặt thì đếm lại trong transition `placing` dưới khoá halt_state.
    if context.trades_today >= limits.max_trades_per_day:
        return Rejected(
            reason=RejectReason.DAILY_TRADE_LIMIT,
            detail=f"{context.trades_today} trades today, limit {limits.max_trades_per_day}",
        )
    if symbol in context.open_symbols:
        return Rejected(reason=RejectReason.POSITION_OPEN, detail=f"{symbol} has a position")
    return None


def _on_loss_side(price: Decimal, signal: Signal) -> bool:
    return price < signal.entry if signal.side is Side.BUY else price > signal.entry


def _on_profit_side(price: Decimal, signal: Signal) -> bool:
    return price > signal.entry if signal.side is Side.BUY else price < signal.entry


def _invalid_levels(signal: Signal, stop: Decimal, target: Decimal) -> str | None:
    """Why the levels cannot be sent, or None; `stop`, `target` are already on the tick grid."""
    if signal.entry <= 0:
        return f"entry {signal.entry} is not positive"
    if not _on_loss_side(signal.stop_loss, signal):
        return f"stop {signal.stop_loss} not on the loss side of {signal.side} entry {signal.entry}"
    if stop <= 0:
        return f"stop {signal.stop_loss} rounds to {stop}, not positive"
    # WATCH: TP làm tròn về phía entry có thể rơi đúng vào entry (TP cách entry < 1 tick).
    if not _on_profit_side(target, signal):
        return f"target {target} not on the profit side of {signal.side} entry {signal.entry}"
    return None


def evaluate_risk(
    signal: Signal, context: RiskContext, rules: InstrumentRules, limits: RiskLimits
) -> OrderPlan | Rejected:
    """An order plan for `signal`, or the first limit it breaks (checked in §4.1 order).

    `signal.entry` anchors sizing and the side checks of stop and target.
    """
    # WATCH: lần kiểm thứ 2 (ngay trước khi đặt, Task 7) phải truyền giá MỚI làm entry:
    # `evaluate_risk(replace(signal, entry=last_price), ...)` sau khi recheck qua. Lệnh market
    # khớp gần last_price, nên size theo entry cũ của tín hiệu sẽ lệch rủi ro thật.
    breach = _account_breach(signal.symbol, context, limits)
    if breach is not None:
        return breach
    # WATCH: SL làm tròn ra xa entry, TP về phía entry; size tính từ SL ĐÃ làm tròn.
    stop = round_stop(signal.stop_loss, signal.side, rules.tick_size)
    target = round_target(signal.take_profit, signal.side, rules.tick_size)
    invalid = _invalid_levels(signal, stop, target)
    if invalid is not None:
        return Rejected(reason=RejectReason.INVALID_STOP, detail=invalid)
    try:
        qty, leverage = position_size(
            equity=context.equity, entry=signal.entry, stop_loss=stop, rules=rules, limits=limits
        )
    except SizeBelowMinimum as err:
        return Rejected(reason=RejectReason.SIZE_BELOW_MINIMUM, detail=str(err))
    return OrderPlan(
        symbol=signal.symbol,
        side=signal.side,
        qty=qty,
        leverage=leverage,
        entry_reference=signal.entry,
        stop_loss=stop,
        take_profit=target,
        risk_amount=qty * per_unit_risk(signal.entry, stop, limits),
    )


def recheck_before_order(
    signal: Signal, last_price: Decimal, max_drift: Decimal
) -> Rejected | None:
    """Why an approved trade must not be placed at `last_price` any more, or None."""
    hit = (
        last_price <= signal.stop_loss
        if signal.side is Side.BUY
        else (last_price >= signal.stop_loss)
    )
    # Checked first: a hit stop is the real reason even when the drift is also too large.
    if hit:
        return Rejected(
            reason=RejectReason.STOP_ALREADY_HIT,
            detail=f"last {last_price} beyond stop {signal.stop_loss}",
        )
    drift = abs(last_price - signal.entry) / signal.entry
    if drift > max_drift:
        return Rejected(reason=RejectReason.STALE_PRICE, detail=f"drift {drift} > {max_drift}")
    return None
