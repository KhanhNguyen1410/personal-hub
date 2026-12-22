"""Pure parts of one trade's life: the order ids we choose, the approval title, fill outcome."""

import uuid
from decimal import ROUND_UP, Decimal
from typing import Final

from trading.domain.market import PlacedOrder, Side
from trading.domain.risk import OrderPlan

# core's limit on an approval title (`MAX_TEXT`); trading does not import core.
MAX_TITLE_LENGTH: Final = 200
CLOSE_ID_PREFIX: Final = "x"
_CLIENT_ID_LENGTH: Final = 32
_CENT: Final = Decimal("0.01")
_SIDE_WORD: Final = {Side.BUY: "LONG", Side.SELL: "SHORT"}
# Statuses that end an order without a fill; any fill at all means a position may exist.
_DEAD_STATUSES: Final = frozenset({"rejected", "cancelled"})


def entry_client_order_id(trade_id: uuid.UUID) -> str:
    """The entry's `clOrdId` (decision #14): derived from the DB id, so a restarted worker can
    look the order up again."""
    return trade_id.hex


def close_client_order_id(trade_id: uuid.UUID) -> str:
    """The emergency close's `clOrdId`: `x` + 31 hex characters, never equal to the entry's."""
    return CLOSE_ID_PREFIX + trade_id.hex[: _CLIENT_ID_LENGTH - len(CLOSE_ID_PREFIX)]


def _plain(value: Decimal) -> str:
    return format(value, "f")


def entry_title(plan: OrderPlan, *, strategy: str) -> str:
    """The approval title (decision #13): Telegram shows only this line, so it has every number."""
    # WATCH: rủi ro hiển thị làm tròn LÊN tới cent: người duyệt không bao giờ thấy số nhỏ hơn thật.
    risk = plan.risk_amount.quantize(_CENT, rounding=ROUND_UP)
    return (
        f"{_SIDE_WORD[plan.side]} {plan.symbol} {_plain(plan.qty)} @ {_plain(plan.entry_reference)}"
        f" · SL {_plain(plan.stop_loss)} · TP {_plain(plan.take_profit)} · {strategy}"
        f" · rủi ro {_plain(risk)} USDT"
    )


def order_landed(order: PlacedOrder) -> bool:
    """Whether a found order may have opened a position: anything but a dead order with no fill."""
    # WATCH: lệnh "cancelled" mà đã khớp một phần vẫn để lại vị thế; chỉ coi là "không vào" khi
    # khối lượng khớp đúng bằng 0.
    return order.status not in _DEAD_STATUSES or order.filled_qty > 0
