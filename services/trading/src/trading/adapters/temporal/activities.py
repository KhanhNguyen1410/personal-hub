"""Trade activities and the payloads that cross Temporal's data converter.

Every number is a string in a payload (history is JSON; a float would lose cents) and turns back
into `Decimal` at both ends. No payload carries an API key: the worker holds it in its exchange.
"""

import uuid
from collections.abc import Callable
from dataclasses import dataclass
from datetime import datetime
from decimal import Decimal
from typing import Any, Final, Literal, Self

from temporalio import activity

from trading.application.trade import Accepted, NotPlaced, Outcome, Refused, TradeUseCases
from trading.domain.journal import TradeFields, TradeStatus
from trading.domain.market import PlacedOrder, Side, Signal
from trading.domain.risk import OrderPlan
from trading.domain.trade import close_client_order_id, entry_client_order_id, order_landed

# `PlaceResult.reason` of a close that found no position: the only "flat" answer.
NO_POSITION_REASON: Final = "no_position"


@dataclass(frozen=True, slots=True, kw_only=True)
class SignalDTO:
    symbol: str
    side: str
    strategy: str
    candle_open_at: datetime
    entry: str
    stop_loss: str
    take_profit: str

    @classmethod
    def from_domain(cls, signal: Signal) -> Self:
        return cls(
            symbol=signal.symbol,
            side=signal.side.value,
            strategy=signal.strategy,
            candle_open_at=signal.candle_open_at,
            entry=str(signal.entry),
            stop_loss=str(signal.stop_loss),
            take_profit=str(signal.take_profit),
        )

    def to_domain(self) -> Signal:
        return Signal(
            symbol=self.symbol,
            side=Side(self.side),
            strategy=self.strategy,
            candle_open_at=self.candle_open_at,
            entry=Decimal(self.entry),
            stop_loss=Decimal(self.stop_loss),
            take_profit=Decimal(self.take_profit),
        )


@dataclass(frozen=True, slots=True, kw_only=True)
class OrderPlanDTO:
    symbol: str
    side: str
    qty: str
    leverage: int
    entry_reference: str
    stop_loss: str
    take_profit: str
    risk_amount: str

    @classmethod
    def from_domain(cls, plan: OrderPlan) -> Self:
        return cls(
            symbol=plan.symbol,
            side=plan.side.value,
            qty=str(plan.qty),
            leverage=plan.leverage,
            entry_reference=str(plan.entry_reference),
            stop_loss=str(plan.stop_loss),
            take_profit=str(plan.take_profit),
            risk_amount=str(plan.risk_amount),
        )

    def to_domain(self) -> OrderPlan:
        return OrderPlan(
            symbol=self.symbol,
            side=Side(self.side),
            qty=Decimal(self.qty),
            leverage=self.leverage,
            entry_reference=Decimal(self.entry_reference),
            stop_loss=Decimal(self.stop_loss),
            take_profit=Decimal(self.take_profit),
            risk_amount=Decimal(self.risk_amount),
        )


@dataclass(frozen=True, slots=True, kw_only=True)
class Prepared:
    """A risk-gate pass: `plan` when the trade may go on, else `rejected` (a `RejectReason`) and
    the `status` the trade ended in."""

    trade_id: str | None
    plan: OrderPlanDTO | None
    rejected: str | None
    status: str | None = None

    @classmethod
    def from_result(cls, result: Accepted | Refused) -> Self:
        if isinstance(result, Accepted):
            plan = OrderPlanDTO.from_domain(result.plan)
            return cls(trade_id=str(result.trade_id), plan=plan, rejected=None)
        trade_id = None if result.trade_id is None else str(result.trade_id)
        return cls(
            trade_id=trade_id,
            plan=None,
            rejected=result.rejected.reason.value,
            status=result.status.value,
        )


@dataclass(frozen=True, slots=True, kw_only=True)
class RecheckRequest:
    trade_id: str
    signal: SignalDTO
    # The qty in the approval the human saw; pass 2 never sends more. None only in histories
    # recorded before final-review S1 (the field is new; Temporal fills the default).
    approved_qty: str | None = None


@dataclass(frozen=True, slots=True, kw_only=True)
class PlaceRequest:
    trade_id: str
    plan: OrderPlanDTO


@dataclass(frozen=True, slots=True, kw_only=True)
class LeverageRequest:
    symbol: str
    leverage: int


@dataclass(frozen=True, slots=True, kw_only=True)
class PlaceResult:
    """`placed`: an order is (or may be) on the exchange. `rejected`: none, journal says `failed`
    (or nothing to close). `halted`: kill switch at the last moment, journal `rejected_by_risk`."""

    status: Literal["placed", "rejected", "halted"]
    exchange_order_id: str | None
    reason: str | None
    avg_price: str | None = None

    @classmethod
    def from_order(cls, order: PlacedOrder) -> Self:
        avg = None if order.avg_price is None else str(order.avg_price)
        if order_landed(order):
            return cls(
                status="placed",
                exchange_order_id=order.exchange_order_id,
                reason=None,
                avg_price=avg,
            )
        return cls(
            status="rejected", exchange_order_id=order.exchange_order_id, reason=order.status
        )


@dataclass(frozen=True, slots=True, kw_only=True)
class TradeNote:
    """A final move without new numbers: `reason` lands in `reject_reason` and the event."""

    trade_id: str
    reason: str


@dataclass(frozen=True, slots=True, kw_only=True)
class OpenRequest:
    trade_id: str
    exchange_order_id: str | None
    avg_price: str | None


class TradeActivities:
    """Thin: each activity converts its payload and calls one use case."""

    def __init__(self, use_cases: TradeUseCases) -> None:
        self._uc = use_cases

    def all(self) -> list[Callable[..., Any]]:
        """Every activity of the class, for `Worker(activities=...)`."""
        return [
            self.prepare_trade,
            self.recheck_and_size,
            self.set_leverage,
            self.place_entry,
            self.reconcile_entry,
            self.verify_stop_loss,
            self.is_halted,
            self.emergency_close,
            self.reconcile_close,
            self.mark_open,
            self.mark_order_lost,
            self.mark_unknown,
            self.mark_failed,
            self.mark_declined,
            self.mark_cancelled,
        ]

    @activity.defn(name="prepare_trade")
    async def prepare_trade(self, signal: SignalDTO) -> Prepared:
        return Prepared.from_result(await self._uc.prepare(signal.to_domain()))

    @activity.defn(name="recheck_and_size")
    async def recheck_and_size(self, request: RecheckRequest) -> Prepared:
        approved = None if request.approved_qty is None else Decimal(request.approved_qty)
        result = await self._uc.recheck(
            uuid.UUID(request.trade_id), request.signal.to_domain(), approved
        )
        return Prepared.from_result(result)

    @activity.defn(name="set_leverage")
    async def set_leverage(self, request: LeverageRequest) -> None:
        await self._uc.set_leverage(request.symbol, request.leverage)

    @activity.defn(name="place_entry")
    async def place_entry(self, request: PlaceRequest) -> PlaceResult:
        result = await self._uc.place(uuid.UUID(request.trade_id), request.plan.to_domain())
        if isinstance(result, NotPlaced):
            halted = result.status is TradeStatus.REJECTED_BY_RISK
            return PlaceResult(
                status="halted" if halted else "rejected",
                exchange_order_id=None,
                reason=result.reason,
            )
        return PlaceResult.from_order(result)

    @activity.defn(name="reconcile_entry")
    async def reconcile_entry(self, request: PlaceRequest) -> PlaceResult:
        client_order_id = entry_client_order_id(uuid.UUID(request.trade_id))
        found = await self._uc.reconcile(request.plan.symbol, client_order_id)
        return PlaceResult.from_order(found)

    @activity.defn(name="verify_stop_loss")
    async def verify_stop_loss(self, request: PlaceRequest) -> bool:
        return await self._uc.verify(request.plan.to_domain())

    @activity.defn(name="is_halted")
    async def is_halted(self) -> bool:
        return await self._uc.kill_switch()

    @activity.defn(name="emergency_close")
    async def emergency_close(self, request: PlaceRequest) -> PlaceResult:
        closed = await self._uc.close(uuid.UUID(request.trade_id), request.plan.symbol)
        if closed is None:
            return PlaceResult(status="rejected", exchange_order_id=None, reason=NO_POSITION_REASON)
        return PlaceResult.from_order(closed)

    @activity.defn(name="reconcile_close")
    async def reconcile_close(self, request: PlaceRequest) -> PlaceResult:
        trade_id = uuid.UUID(request.trade_id)
        found = await self._uc.reconcile(request.plan.symbol, close_client_order_id(trade_id))
        return PlaceResult.from_order(found)

    @activity.defn(name="mark_open")
    async def mark_open(self, request: OpenRequest) -> None:
        fields = TradeFields(
            exchange_order_id=request.exchange_order_id,
            entry_price=None if request.avg_price is None else Decimal(request.avg_price),
        )
        detail = {"exchange_order_id": request.exchange_order_id or ""}
        outcome = Outcome(
            to=TradeStatus.OPEN, event="stop_loss_verified", detail=detail, fields=fields
        )
        await self._uc.record(uuid.UUID(request.trade_id), outcome)

    @activity.defn(name="mark_order_lost")
    async def mark_order_lost(self, note: TradeNote) -> str:
        """End a trade whose entry was never found; returns the status it ended in."""
        status = await self._uc.resolve_lost(uuid.UUID(note.trade_id), note.reason)
        return status.value

    @activity.defn(name="mark_unknown")
    async def mark_unknown(self, note: TradeNote) -> None:
        await self._note(note, TradeStatus.UNKNOWN, "alert")

    @activity.defn(name="mark_failed")
    async def mark_failed(self, note: TradeNote) -> None:
        await self._note(note, TradeStatus.FAILED, "order")

    @activity.defn(name="mark_declined")
    async def mark_declined(self, note: TradeNote) -> None:
        await self._note(note, TradeStatus.DECLINED, "approval")

    @activity.defn(name="mark_cancelled")
    async def mark_cancelled(self, note: TradeNote) -> None:
        await self._note(note, TradeStatus.CANCELLED_STALE, "recheck")

    async def _note(self, note: TradeNote, to: TradeStatus, event: str) -> None:
        outcome = Outcome(
            to=to,
            event=event,
            detail={"reason": note.reason},
            fields=TradeFields(reject_reason=note.reason),
        )
        await self._uc.record(uuid.UUID(note.trade_id), outcome)
