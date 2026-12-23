"""Fake trade activities under the real names, for `TradeWorkflow` on a time-skipping server.

`FakeTrading` plays the exchange and the journal at the level the workflow sees: what each
activity returns, and how often it was called. Approvals come from `approval_probe.FakeCore`.
"""

import asyncio
import uuid
from collections import Counter
from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import UTC, datetime, timedelta
from typing import Any, Final, Literal

from temporalio import activity

from hub_common.temporal.approval import NotificationRequest
from trading.adapters.temporal.activities import (
    LeverageRequest,
    OpenRequest,
    OrderPlanDTO,
    PlaceRequest,
    PlaceResult,
    Prepared,
    RecheckRequest,
    SignalDTO,
    TradeNote,
)
from trading.domain.errors import ExchangeError, InvalidTransition
from trading.domain.journal import TradeStatus, can_transition

TRADE_ID: Final = "5b0c7a7e-2f4d-4e43-9c55-2d6b8f1a9e01"
SIGNAL: Final = SignalDTO(
    symbol="BTCUSDT",
    side="buy",
    strategy="rsi_trend",
    candle_open_at=datetime(2026, 12, 22, 2, 45, tzinfo=UTC),
    entry="100000",
    stop_loss="99000",
    take_profit="102000",
)
PLAN: Final = OrderPlanDTO(
    symbol="BTCUSDT",
    side="buy",
    qty="0.06",
    leverage=3,
    entry_reference="100000",
    stop_loss="99000.0",
    take_profit="102000.0",
    risk_amount="68.358",
)
ACCEPTED: Final = Prepared(trade_id=TRADE_ID, plan=PLAN, rejected=None)

# How `place_entry` behaves:
#   placed         accepted, returns normally
#   rejected       the exchange refused it (journal `failed`), returns normally
#   halted         kill switch at the last moment, returns normally
#   lost           raises; the order never reached the exchange
#   landed         raises after the exchange accepted the order (lost answer)
#   timeout_landed the order lands, then the activity hangs past its start-to-close timeout
#   crashed        raises BEFORE `placing` commits (DB down, worker died): nothing was sent
PlaceMode = Literal["placed", "rejected", "halted", "lost", "landed", "timeout_landed", "crashed"]
# How `verify_stop_loss` behaves: True, False, or "invisible" (raises every time).
VerifyMode = bool | Literal["invisible"]
# What `emergency_close` answers in each non-raising mode.
CLOSE_ANSWERS: Final = {
    "closed": PlaceResult(status="placed", exchange_order_id="close-1", reason=None),
    "dead": PlaceResult(status="rejected", exchange_order_id="close-1", reason="cancelled"),
    "flat": PlaceResult(status="rejected", exchange_order_id=None, reason="no_position"),
}
HANG: Final = 3600.0  # seconds; far past every activity timeout


class FakeOutageError(RuntimeError):
    """What a fake raises for a lost answer or a not-found order."""


@dataclass
class FakeTrading:
    prepared: Prepared = ACCEPTED
    halted: bool = False
    kill_switch_on: bool = False  # what `is_halted` answers once the entry is placed
    stale: bool = False
    recheck_fails: bool = False
    place_mode: PlaceMode = "placed"
    verify: VerifyMode = True
    # closed: the close filled · lost: raises · dead: cancelled with nothing filled (position still
    # there) · flat: the exchange had no position to close
    close_mode: Literal["closed", "lost", "dead", "flat"] = "closed"
    verify_blocks: bool = False
    # The order shows in lookups only this long after the first lookup (None: as soon as it exists).
    visible_after: timedelta | None = None
    # The journal, as the real one enforces it: a mark the lifecycle refuses raises.
    status: TradeStatus = TradeStatus.AWAITING_APPROVAL
    first_lookup: datetime | None = None
    last_lookup: datetime | None = None
    mark_lost_fails: bool = False
    marks_fail: bool = False  # Postgres is down: `mark_open` and the notes raise
    entry_dies: bool = False  # accepted as `new`, then cancelled by the engine with no fill
    # `reconcile_entry` raises this (an `ExchangeError` subclass) for the first
    # `reconcile_error_calls` lookups, or every time when that is None.
    reconcile_error: type[ExchangeError] | None = None
    reconcile_error_calls: int | None = None
    calls: Counter[str] = field(default_factory=Counter)
    rechecks: list[RecheckRequest] = field(default_factory=list)
    on_exchange: set[str] = field(default_factory=set)
    marks: list[tuple[str, Any]] = field(default_factory=list)
    notifications: list[NotificationRequest] = field(default_factory=list)
    placed: asyncio.Event = field(default_factory=asyncio.Event)
    verifying: asyncio.Event = field(default_factory=asyncio.Event)

    def statuses(self) -> list[str]:
        return [name for name, _ in self.marks]

    def move(self, to: TradeStatus) -> None:
        if not can_transition(self.status, to):
            message = f"{self.status} -> {to}"
            raise InvalidTransition(message)
        self.status = to

    def activities(self) -> list[Callable[..., Any]]:
        return [*self._lifecycle(), *self._orders(), *self._marks()]

    def _lifecycle(self) -> list[Callable[..., Any]]:
        @activity.defn(name="prepare_trade")
        async def prepare_trade(_: SignalDTO) -> Prepared:
            self.calls["prepare_trade"] += 1
            return self.prepared

        @activity.defn(name="recheck_and_size")
        async def recheck_and_size(request: RecheckRequest) -> Prepared:
            self.calls["recheck_and_size"] += 1
            self.rechecks.append(request)
            if self.recheck_fails:
                raise FakeOutageError
            if self.halted:
                self.move(TradeStatus.REJECTED_BY_RISK)
                return Prepared(
                    trade_id=request.trade_id,
                    plan=None,
                    rejected="halted",
                    status="rejected_by_risk",
                )
            if self.stale:
                self.move(TradeStatus.CANCELLED_STALE)
                return Prepared(
                    trade_id=request.trade_id,
                    plan=None,
                    rejected="stale_price",
                    status="cancelled_stale",
                )
            return ACCEPTED

        @activity.defn(name="set_leverage")
        async def set_leverage(_: LeverageRequest) -> None:
            self.calls["set_leverage"] += 1

        @activity.defn(name="send_notification")
        async def send_notification(request: NotificationRequest) -> None:
            self.notifications.append(request)

        return [prepare_trade, recheck_and_size, set_leverage, send_notification]

    def _orders(self) -> list[Callable[..., Any]]:
        @activity.defn(name="place_entry")
        async def place_entry(request: PlaceRequest) -> PlaceResult:
            self.calls["place_entry"] += 1
            return await self._place(uuid.UUID(request.trade_id).hex)

        @activity.defn(name="reconcile_entry")
        async def reconcile_entry(request: PlaceRequest) -> PlaceResult:
            self.calls["reconcile_entry"] += 1
            self._maybe_fail_lookup()
            return self._find(uuid.UUID(request.trade_id).hex)

        @activity.defn(name="verify_stop_loss")
        async def verify_stop_loss(_: PlaceRequest) -> bool:
            self.calls["verify_stop_loss"] += 1
            self.verifying.set()
            if self.verify_blocks:
                await asyncio.sleep(HANG)  # cancelled when its worker stops
            if self.verify == "invisible":
                raise FakeOutageError
            return self.verify

        @activity.defn(name="is_halted")
        async def is_halted() -> bool:
            self.calls["is_halted"] += 1
            return self.kill_switch_on

        @activity.defn(name="emergency_close")
        async def emergency_close(_: PlaceRequest) -> PlaceResult:
            self.calls["emergency_close"] += 1
            if self.close_mode == "lost":
                raise FakeOutageError
            return CLOSE_ANSWERS[self.close_mode]

        @activity.defn(name="reconcile_close")
        async def reconcile_close(_: PlaceRequest) -> PlaceResult:
            self.calls["reconcile_close"] += 1
            raise FakeOutageError

        return [
            place_entry,
            reconcile_entry,
            verify_stop_loss,
            is_halted,
            emergency_close,
            reconcile_close,
        ]

    async def _place(self, client_order_id: str) -> PlaceResult:
        mode = self.place_mode
        self.placed.set()
        if mode == "crashed":
            raise FakeOutageError
        if mode == "halted":
            self.move(TradeStatus.REJECTED_BY_RISK)
            return PlaceResult(status="halted", exchange_order_id=None, reason="halted")
        self.move(TradeStatus.PLACING)  # committed before anything is sent
        if mode == "rejected":
            self.move(TradeStatus.FAILED)
            reason = "exchange_rejected:51008"
            return PlaceResult(status="rejected", exchange_order_id=None, reason=reason)
        if mode != "lost":
            self.on_exchange.add(client_order_id)
        if mode == "placed":
            return PlaceResult(status="placed", exchange_order_id="ord-1", reason=None)
        if mode == "timeout_landed":
            await asyncio.sleep(HANG)
        raise FakeOutageError

    def _maybe_fail_lookup(self) -> None:
        limit = self.reconcile_error_calls
        if self.reconcile_error is not None and (
            limit is None or self.calls["reconcile_entry"] <= limit
        ):
            message = "lookup failed"
            raise self.reconcile_error(message)

    def _find(self, client_order_id: str) -> PlaceResult:
        now = activity.info().current_attempt_scheduled_time
        self.first_lookup = self.first_lookup or now
        self.last_lookup = now
        hidden = self.visible_after is not None and now - self.first_lookup < self.visible_after
        if client_order_id not in self.on_exchange or hidden:
            raise FakeOutageError
        if self.entry_dies:
            return PlaceResult(status="rejected", exchange_order_id="ord-1", reason="cancelled")
        return PlaceResult(
            status="placed", exchange_order_id="ord-1", reason=None, avg_price="100010"
        )

    def _marks(self) -> list[Callable[..., Any]]:
        @activity.defn(name="mark_open")
        async def mark_open(request: OpenRequest) -> None:
            if self.marks_fail:
                raise FakeOutageError
            self.move(TradeStatus.OPEN)
            self.marks.append(("open", request))

        @activity.defn(name="mark_order_lost")
        async def mark_order_lost(request: TradeNote) -> str:
            if self.mark_lost_fails:
                raise FakeOutageError
            # As `ResolveLostEntry`: never sent → cancelled_stale; sent (placing) → unknown.
            target = (
                TradeStatus.CANCELLED_STALE
                if self.status is TradeStatus.AWAITING_APPROVAL
                else TradeStatus.UNKNOWN
            )
            self.move(target)
            self.marks.append(("order_lost", request))
            return target.value

        targets = {
            "unknown": TradeStatus.UNKNOWN,
            "failed": TradeStatus.FAILED,
            "declined": TradeStatus.DECLINED,
            "cancelled": TradeStatus.CANCELLED_STALE,
        }

        def note(name: str) -> Callable[..., Any]:
            @activity.defn(name=f"mark_{name}")
            async def mark(request: TradeNote) -> None:
                if self.marks_fail:
                    raise FakeOutageError
                self.move(targets[name])
                self.marks.append((name, request))

            return mark

        return [mark_open, mark_order_lost, *(note(n) for n in targets)]
