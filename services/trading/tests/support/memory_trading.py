"""In-memory `TradeJournal` and `RiskStateStore` for use-case unit tests (no Postgres)."""

import uuid
from collections.abc import Mapping
from dataclasses import dataclass, field
from dataclasses import fields as dataclass_fields
from datetime import date, datetime
from decimal import Decimal

from trading.domain.errors import InvalidTransition, TradeNotFound, TradingHalted
from trading.domain.journal import (
    COUNTED_STATUSES,
    LIVE_STATUSES,
    TradeFields,
    TradeRef,
    TradeStatus,
    can_transition,
)
from trading.domain.market import Signal
from trading.domain.risk import Rejected, RejectReason, RiskContext


@dataclass
class MemoryTrade:
    signal: Signal
    status: TradeStatus
    reject_reason: str | None = None
    fields: dict[str, object] = field(default_factory=dict)
    events: list[tuple[str, dict[str, str]]] = field(default_factory=list)


@dataclass
class MemoryTradingState:
    """Journal and risk state sharing one `halted` flag, as the two tables do in Postgres."""

    halted: bool = False
    day_start_equity: Decimal | None = None
    placed_today: int = 0
    trades: dict[uuid.UUID, MemoryTrade] = field(default_factory=dict)

    # --- TradeJournal ----------------------------------------------------------------------
    async def open_signal(self, signal: Signal, *, now: datetime) -> uuid.UUID | Rejected:
        for trade_id, trade in self.trades.items():
            if trade.signal == signal:
                return trade_id
            if trade.signal.symbol == signal.symbol and trade.status in LIVE_STATUSES:
                rejected = Rejected(reason=RejectReason.POSITION_OPEN, detail="live trade")
                await self.record_rejection(signal, rejected, now=now)
                return rejected
        trade_id = uuid.uuid4()
        self.trades[trade_id] = MemoryTrade(signal, TradeStatus.AWAITING_APPROVAL)
        self.trades[trade_id].events.append(("signal", {}))
        return trade_id

    async def record_rejection(
        self,
        signal: Signal,
        rejected: Rejected,
        *,
        now: datetime,  # noqa: ARG002 - matches the port
    ) -> uuid.UUID:
        trade_id = uuid.uuid4()
        trade = MemoryTrade(signal, TradeStatus.REJECTED_BY_RISK, rejected.reason.value)
        trade.events.append(("risk", {"reason": rejected.reason.value}))
        self.trades[trade_id] = trade
        return trade_id

    async def transition(  # noqa: PLR0913 - mirrors the port
        self,
        trade_id: uuid.UUID,
        to: TradeStatus,
        *,
        event: str,
        detail: Mapping[str, str],
        now: datetime,  # noqa: ARG002 - matches the port
        fields: TradeFields | None = None,
    ) -> None:
        trade = self._get(trade_id)
        if to is TradeStatus.PLACING and self.halted:
            raise TradingHalted(str(trade_id))
        if not can_transition(trade.status, to):
            message = f"{trade.status} -> {to}"
            raise InvalidTransition(message)
        trade.status = to
        if fields is not None:
            values = {f.name: getattr(fields, f.name) for f in dataclass_fields(fields)}
            trade.fields.update({k: v for k, v in values.items() if v is not None})
            trade.reject_reason = fields.reject_reason or trade.reject_reason
        trade.events.append((event, dict(detail)))

    async def record_event(
        self,
        trade_id: uuid.UUID,
        *,
        event: str,
        detail: Mapping[str, str],
        now: datetime,  # noqa: ARG002 - matches the port
    ) -> None:
        self._get(trade_id).events.append((event, dict(detail)))

    async def status_of(self, trade_id: uuid.UUID) -> TradeStatus:
        return self._get(trade_id).status

    async def live_trades(self) -> list[TradeRef]:
        return []

    async def trades_today(self, day: date) -> int:  # noqa: ARG002 - one day only
        return self.placed_today + sum(
            1 for t in self.trades.values() if t.status in COUNTED_STATUSES
        )

    # --- RiskStateStore (the parts the trade use cases read) --------------------------------
    async def context(
        self, *, equity: Decimal, day: date, open_symbols: frozenset[str]
    ) -> RiskContext:
        if self.day_start_equity is None:
            self.day_start_equity = equity
        return RiskContext(
            equity=equity,
            day_start_equity=self.day_start_equity,
            trades_today=await self.trades_today(day),
            open_symbols=open_symbols,
            halted=self.halted,
        )

    async def is_halted(self) -> bool:
        return self.halted

    # --- for assertions --------------------------------------------------------------------
    def _get(self, trade_id: uuid.UUID) -> MemoryTrade:
        try:
            return self.trades[trade_id]
        except KeyError as err:
            raise TradeNotFound(str(trade_id)) from err

    def status(self, trade_id: uuid.UUID) -> TradeStatus:
        return self._get(trade_id).status

    def event_kinds(self, trade_id: uuid.UUID) -> list[str]:
        return [kind for kind, _ in self._get(trade_id).events]
