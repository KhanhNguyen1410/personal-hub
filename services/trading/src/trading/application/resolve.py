"""Operator command: end a trade the exchange holds nothing of, when the sync has no proof."""

import uuid
from collections.abc import Callable
from dataclasses import dataclass
from datetime import datetime
from decimal import Decimal
from typing import Final

from trading.application.closing import close_evidence
from trading.application.ports import AccountExchange, TradeJournal
from trading.domain.errors import ResolveRefused
from trading.domain.journal import TradeFields, TradeRef, TradeStatus
from trading.domain.market import PlacedOrder

RESOLVABLE: Final = frozenset({TradeStatus.UNKNOWN, TradeStatus.OPEN})
_STILL_FILLING: Final = frozenset({"new", "partially_filled"})


@dataclass(frozen=True, slots=True, kw_only=True)
class ResolveTrade:
    """`unknown` (or `open`) → `closed`, only while the exchange has no order and no position.

    There is no way to force `open`: a position with a stop-loss is reopened by the sync, and one
    without a stop must get one, or be closed, on the exchange first.
    """

    exchange: AccountExchange
    journal: TradeJournal
    clock: Callable[[], datetime]

    async def __call__(
        self, trade_id: uuid.UUID, *, reason: str, without_pnl: bool = False
    ) -> Decimal | None:
        """The booked PnL, or None when the exchange has no complete record of the close.

        `without_pnl`: accept, for good, a trade that filled but whose close the exchange never
        published in full; recorded in the event.

        Raises:
            ResolveRefused: blank reason, wrong status, the exchange still has an order or a
                position, or the close of a filled trade is not published yet.
            ExchangeError: the exchange could not answer; nothing changed.
            InvalidTransition: the sync moved the trade meanwhile.
        """
        if not reason.strip():
            message = "a reason is required: it is the audit trail"
            raise ResolveRefused(message)
        trade = await self._resolvable(trade_id)
        entry = await self._require_nothing_on_exchange(trade)
        evidence = await close_evidence(self.exchange, trade)
        filled = trade.status is TradeStatus.OPEN or (entry is not None and entry.filled_qty > 0)
        # WATCH: `closed` là trạng thái cuối: ghi trước khi có closed-pnl là mất hẳn PnL.
        if evidence is None and filled and not without_pnl:
            message = (
                f"{trade.symbol} filled, but closed-pnl does not cover its close yet; try again "
                "later, or accept an empty PnL with --without-pnl"
            )
            raise ResolveRefused(message)
        now = self.clock()
        pnl = None if evidence is None else evidence.pnl
        fields = TradeFields(
            realized_pnl=pnl,
            closed_at=now if evidence is None else evidence.closed_at,
            entry_price=None if evidence is None else evidence.entry_price,
        )
        # WATCH: không có bằng chứng thì PnL để trống, không đoán 0.
        booked = "unknown" if pnl is None else str(pnl)
        detail = {"via": "operator", "reason": reason.strip(), "pnl": booked}
        if without_pnl:
            detail["without_pnl"] = "true"
        await self.journal.transition(
            trade.id, TradeStatus.CLOSED, event="closed", detail=detail, now=now, fields=fields
        )
        return pnl

    async def _resolvable(self, trade_id: uuid.UUID) -> TradeRef:
        for trade in await self.journal.live_trades():
            if trade.id == trade_id and trade.status in RESOLVABLE:
                return trade
        message = f"trade {trade_id} is not in `unknown` or `open`"
        raise ResolveRefused(message)

    async def _require_nothing_on_exchange(self, trade: TradeRef) -> PlacedOrder | None:
        """Refuse while an order or a position is there; answers the entry order, if known."""
        # WATCH: tra lệnh TRƯỚC, đọc vị thế SAU: lệnh khớp giữa hai lần đọc sẽ hiện ở vị thế.
        entry = None
        if trade.client_order_id is not None:
            entry = await self.exchange.find_order(trade.symbol, trade.client_order_id)
        if entry is not None and entry.status in _STILL_FILLING:
            message = f"the entry order of {trade.symbol} may still fill ({entry.status})"
            raise ResolveRefused(message)
        if any(p.symbol == trade.symbol for p in await self.exchange.positions()):
            message = f"the exchange still has a position on {trade.symbol}; close it there first"
            raise ResolveRefused(message)
        return entry
