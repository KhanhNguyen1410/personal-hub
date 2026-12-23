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
    AccountSnapshot,
    HaltState,
    TradeFields,
    TradeRef,
    TradeStatus,
    can_transition,
)
from trading.domain.market import Signal
from trading.domain.risk import Rejected, RejectReason, RiskContext

HALT_ID = uuid.UUID("11111111-2222-3333-4444-555555555555")


@dataclass
class MemoryTrade:
    signal: Signal
    status: TradeStatus
    reject_reason: str | None = None
    fields: dict[str, object] = field(default_factory=dict)
    events: list[tuple[str, dict[str, str]]] = field(default_factory=list)
    created_at: datetime | None = None


@dataclass
class MemoryTradingState:
    """Journal and risk state sharing one `halted` flag, as the two tables do in Postgres."""

    halted: bool = False
    halt_id: uuid.UUID = HALT_ID
    day_start_equity: Decimal | None = None  # a test may pin it over `day_starts`
    placed_today: int = 0
    day_starts: dict[date, Decimal] = field(default_factory=dict)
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
        self.trades[trade_id] = MemoryTrade(signal, TradeStatus.AWAITING_APPROVAL, created_at=now)
        self.trades[trade_id].events.append(("signal", {}))
        return trade_id

    async def record_rejection(
        self,
        signal: Signal,
        rejected: Rejected,
        *,
        now: datetime,  # noqa: ARG002 - matches the port
    ) -> uuid.UUID:
        for known_id, known in self.trades.items():
            if known.signal == signal and known.status is TradeStatus.AWAITING_APPROVAL:
                known.status = TradeStatus.REJECTED_BY_RISK
                known.reject_reason = rejected.reason.value
                known.events.append(("risk", {"reason": rejected.reason.value}))
                return known_id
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
        now: datetime,
        fields: TradeFields | None = None,
    ) -> None:
        trade = self._get(trade_id)
        if to is TradeStatus.PLACING and self.halted:
            raise TradingHalted(str(trade_id))
        if not can_transition(trade.status, to):
            message = f"{trade.status} -> {to}"
            raise InvalidTransition(message)
        trade.status = to
        if to is TradeStatus.PLACING:
            trade.fields["opened_at"] = now  # stamped at `placing`, like the SQL journal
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
        return [
            TradeRef(
                id=trade_id,
                symbol=trade.signal.symbol,
                side=trade.signal.side,
                status=trade.status,
                client_order_id=_text(trade.fields.get("client_order_id")),
                exchange_order_id=_text(trade.fields.get("exchange_order_id")),
                opened_at=_when(trade.fields.get("opened_at")),
                stop_loss=_decimal(trade.fields.get("stop_loss")),
                qty=_decimal(trade.fields.get("qty")),
                created_at=trade.created_at,
            )
            for trade_id, trade in self.trades.items()
            if trade.status in LIVE_STATUSES
        ]

    def seed(  # noqa: PLR0913 - test helper, every argument keyword-only
        self,
        status: TradeStatus,
        *,
        signal: Signal,
        client_order_id: str | None = None,
        exchange_order_id: str | None = None,
        opened_at: datetime | None = None,
        stop_loss: Decimal | None = None,
        qty: Decimal | None = None,
        created_at: datetime | None = None,
    ) -> uuid.UUID:
        """Put a trade straight into `status` (what the workflow would have left behind)."""
        trade_id = uuid.uuid4()
        trade = MemoryTrade(signal, status, created_at=created_at)
        trade.fields.update(
            {
                k: v
                for k, v in {
                    "client_order_id": client_order_id,
                    "exchange_order_id": exchange_order_id,
                    "opened_at": opened_at,
                    "stop_loss": stop_loss,
                    "qty": qty,
                }.items()
                if v is not None
            }
        )
        self.trades[trade_id] = trade
        return trade_id

    def fields(self, trade_id: uuid.UUID) -> dict[str, object]:
        return self._get(trade_id).fields

    async def trades_today(self, day: date) -> int:  # noqa: ARG002 - one day only
        return self.placed_today + sum(
            1 for t in self.trades.values() if t.status in COUNTED_STATUSES
        )

    # --- RiskStateStore (the parts the trade use cases read) --------------------------------
    async def context(
        self, *, equity: Decimal, day: date, open_symbols: frozenset[str]
    ) -> RiskContext:
        await self.record_day_start(day=day, equity=equity)
        return RiskContext(
            equity=equity,
            day_start_equity=self.day_start_equity or self.day_starts[day],
            trades_today=await self.trades_today(day),
            open_symbols=open_symbols,
            halted=self.halted,
        )

    async def record_day_start(self, *, day: date, equity: Decimal) -> None:
        self.day_starts.setdefault(day, equity)

    async def is_halted(self) -> bool:
        return self.halted

    async def halt_state(self) -> HaltState:
        return HaltState(
            halted=self.halted,
            halt_id=self.halt_id if self.halted else None,
            halted_at=None,
            halted_by=None,
            released_at=None,
        )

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


def _text(value: object) -> str | None:
    return None if value is None else str(value)


def _when(value: object) -> datetime | None:
    return value if isinstance(value, datetime) else None


@dataclass
class MemorySnapshots:
    """`SnapshotStore` that keeps the newest `taken_at`, like the SQL one."""

    saved: list[AccountSnapshot] = field(default_factory=list)

    async def save(self, snapshot: AccountSnapshot) -> None:
        self.saved.append(snapshot)

    async def latest(self) -> AccountSnapshot | None:
        return max(self.saved, key=lambda s: s.taken_at, default=None)


def _decimal(value: object) -> Decimal | None:
    return value if isinstance(value, Decimal) else None
