"""What the exchange says about a position that is gone: the proof a trade needs to be `closed`."""

from dataclasses import dataclass
from datetime import datetime
from decimal import Decimal
from typing import Final

from trading.application.ports import AccountExchange
from trading.domain.journal import TradeRef, TradeStatus
from trading.domain.market import ClosedPnl, PlacedOrder

# Statuses in which an order will not fill any further.
_FINAL: Final = frozenset({"filled", "cancelled", "rejected"})


@dataclass(frozen=True, slots=True, kw_only=True)
class CloseEvidence:
    """The whole close of one trade; `pnl` is net of fees, `entry_price` is the real average."""

    pnl: Decimal
    closed_at: datetime
    entry_price: Decimal


async def close_evidence(exchange: AccountExchange, trade: TradeRef) -> CloseEvidence | None:
    """The trade's close, or None while the exchange has not published all of it.

    Raises:
        ExchangeError: the exchange could not answer; nothing is known.
    """
    if trade.opened_at is None:
        return None
    # WATCH: closed-pnl mang order id của lệnh ĐÓNG (không phải lệnh vào), nên khớp theo symbol +
    # thời gian. Mỗi cặp chỉ có một lệnh sống của bot, nhưng người vẫn có thể giao dịch tay trên
    # cùng tài khoản: `_covers` đòi thêm bằng chứng là lệnh vào CỦA TA đã khớp.
    records = await exchange.closed_pnl(trade.symbol, since=trade.opened_at)
    if not records or not await _covers(exchange, trade, records):
        return None
    return CloseEvidence(
        pnl=sum((r.pnl for r in records), Decimal(0)),
        closed_at=max(r.closed_at for r in records),
        entry_price=_average_entry(records),
    )


async def own_fill(exchange: AccountExchange, trade: TradeRef) -> PlacedOrder | None:
    """The trade's own entry order if any of it filled, else None.

    Raises:
        ExchangeError: the exchange could not answer; nothing is known.
    """
    if trade.client_order_id is None:
        return None
    entry = await exchange.find_order(trade.symbol, trade.client_order_id)
    return entry if entry is not None and entry.filled_qty > 0 else None


async def _covers(exchange: AccountExchange, trade: TradeRef, records: list[ClosedPnl]) -> bool:
    # WATCH: đóng từng phần có nhiều bản ghi và sàn đăng không cùng lúc. `closed` là trạng thái
    # cuối, nên phải đủ khối lượng mới ghi; ghi sớm là PnL sai vĩnh viễn.
    closed = sum((r.qty for r in records), Decimal(0))
    if closed <= 0:
        return False
    # `open` was only written once the entry had landed; nothing says so for `unknown`, where a
    # later manual trade on the same pair would pass for this one.
    landed = trade.status is not TradeStatus.UNKNOWN
    if landed and trade.qty is not None and closed >= trade.qty:
        return True
    # A market entry can fill in part and cancel the rest: its filled qty is what must be closed.
    entry = await own_fill(exchange, trade)
    return entry is not None and entry.status in _FINAL and closed >= entry.filled_qty


def _average_entry(records: list[ClosedPnl]) -> Decimal:
    prices = {r.entry_price for r in records}
    if len(prices) == 1:
        return prices.pop()
    total = sum((r.qty for r in records), Decimal(0))
    return sum((r.entry_price * r.qty for r in records), Decimal(0)) / total
