"""Position size and price rounding: every rounding goes the way that risks less money."""

from dataclasses import dataclass
from decimal import ROUND_CEILING, ROUND_FLOOR, Decimal, localcontext

from trading.domain.errors import SizeBelowMinimum
from trading.domain.market import InstrumentRules, Side


@dataclass(frozen=True, slots=True, kw_only=True)
class RiskLimits:
    """The §4.1 limits, built from `TradingSettings` by bootstrap. Fractions: `0.01` is 1 %."""

    risk_per_trade: Decimal
    max_daily_loss: Decimal
    max_margin_fraction: Decimal
    max_trades_per_day: int
    max_leverage: int
    taker_fee: Decimal  # per side, fraction: 0.0005 = 0.05 %
    slippage: Decimal  # per side, fraction


def _to_grid(value: Decimal, step: Decimal, rounding: str) -> Decimal:
    return (value / step).to_integral_value(rounding=rounding) * step


def round_stop(price: Decimal, side: Side, tick: Decimal) -> Decimal:
    """Stop-loss on the tick grid, moved away from the entry (long: down, short: up)."""
    # WATCH: SL làm tròn ra xa entry nên khoảng cách tới SL chỉ dài thêm; size tính sau đó từ SL
    # đã làm tròn, nên lỗ khi chạm SL vẫn ≤ rủi ro cho phép. Làm tròn về phía entry là lỗ quá mức.
    return _to_grid(price, tick, ROUND_FLOOR if side is Side.BUY else ROUND_CEILING)


def round_target(price: Decimal, side: Side, tick: Decimal) -> Decimal:
    """Take-profit on the tick grid, moved towards the entry (long: down, short: up)."""
    # WATCH: TP về phía entry: chốt lời sớm hơn một tick, không bao giờ đặt xa hơn chiến lược tính.
    return _to_grid(price, tick, ROUND_FLOOR if side is Side.BUY else ROUND_CEILING)


def per_unit_risk(entry: Decimal, stop_loss: Decimal, limits: RiskLimits) -> Decimal:
    """Loss per unit if the stop is hit: price distance plus fee and slippage on both legs."""
    # WATCH: phí + trượt giá tính ở cả lúc vào (theo entry) và lúc ra ở SL (theo stop_loss);
    # thiếu một chân là size quá lớn và lỗ thật vượt 1% equity (Khánh chốt 22/12/2026).
    cost_rate = limits.taker_fee + limits.slippage
    return abs(entry - stop_loss) + cost_rate * (entry + stop_loss)


def position_size(  # noqa: PLR0913 - signature fixed by plan-p4 Task 3; keyword-only
    *,
    equity: Decimal,
    entry: Decimal,
    stop_loss: Decimal,
    rules: InstrumentRules,
    limits: RiskLimits,
) -> tuple[Decimal, int]:
    """Quantity and leverage so the loss at the stop, costs included, is at most `risk_per_trade`.

    Precondition (checked by the risk gate, not here): `entry > 0` and `entry != stop_loss`.

    Raises:
        SizeBelowMinimum: The rounded quantity is zero or below `rules.min_qty`.
    """
    # WATCH: int() cắt phần lẻ (2.5x → 2x): đòn bẩy chỉ có thể thấp hơn giới hạn của sàn.
    leverage = min(limits.max_leverage, int(rules.max_leverage))
    # WATCH: mọi phép chia ở đây làm tròn XUỐNG (ROUND_FLOOR), kể cả ở chữ số thứ 28 của Decimal,
    # nên qty không bao giờ vượt giá trị đúng; rồi qty làm tròn xuống theo qty_step của sàn.
    with localcontext() as ctx:
        ctx.rounding = ROUND_FLOOR
        qty_risk = equity * limits.risk_per_trade / per_unit_risk(entry, stop_loss, limits)
        qty_margin = equity * limits.max_margin_fraction * leverage / entry
        qty = _to_grid(min(qty_risk, qty_margin), rules.qty_step, ROUND_FLOOR)
    # WATCH: min_qty = 0 hoặc đòn bẩy 0 vẫn cho qty 0; lệnh 0 không bao giờ được coi là hợp lệ.
    if qty <= 0 or qty < rules.min_qty:
        msg = f"size {qty} below minimum {rules.min_qty}"
        raise SizeBelowMinimum(msg)
    return qty, leverage
