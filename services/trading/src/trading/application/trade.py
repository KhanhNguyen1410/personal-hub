"""Use cases behind the trade activities (plan-p4 Task 7, ADR-015). One activity, one use case.

The workflow decides the order of the steps; each use case does one step and writes the journal.
LEARN: journal là sự thật của vòng đời lệnh; workflow chỉ là người điều phối. Mỗi bước ghi trạng
thái TRƯỚC khi làm việc có hậu quả (chuyển `placing` trước khi gửi lệnh).
"""

import uuid
from collections.abc import Callable, Mapping
from dataclasses import dataclass, field, replace
from datetime import datetime
from decimal import Decimal

from hub_common.temporal.time import business_date
from trading.application.ports import (
    MarketDataReader,
    OrderPlacer,
    PositionReader,
    RiskContextReader,
    TradeJournal,
)
from trading.domain.errors import (
    NO_POSITION_CODE,
    ExchangeRejected,
    InvalidTransition,
    OrderNotFoundYet,
    PositionNotVisible,
    TradingHalted,
)
from trading.domain.journal import TradeFields, TradeStatus
from trading.domain.market import EntryOrder, InstrumentRules, PlacedOrder, Signal
from trading.domain.risk import (
    OrderPlan,
    Rejected,
    RejectReason,
    RiskContext,
    RiskLimits,
    evaluate_risk,
    recheck_before_order,
)
from trading.domain.sizing import per_unit_risk
from trading.domain.trade import close_client_order_id, entry_client_order_id, order_landed

Clock = Callable[[], datetime]

# Reasons that mean "the market moved", not "a limit was hit": the trade ends `cancelled_stale`.
STALE_REASONS = frozenset({RejectReason.STALE_PRICE, RejectReason.STOP_ALREADY_HIT})
# Where a refused recheck leaves the trade.
STALE_OR_REJECTED = frozenset({TradeStatus.CANCELLED_STALE, TradeStatus.REJECTED_BY_RISK})


@dataclass(frozen=True, slots=True, kw_only=True)
class Accepted:
    trade_id: uuid.UUID
    plan: OrderPlan


@dataclass(frozen=True, slots=True, kw_only=True)
class Refused:
    """The trade ends here without an order; `trade_id` is None only if no row could be kept."""

    trade_id: uuid.UUID | None
    status: TradeStatus
    rejected: Rejected


@dataclass(frozen=True, slots=True, kw_only=True)
class NotPlaced:
    """No order is on the exchange; the journal already says why (`failed`, `rejected_by_risk`)."""

    status: TradeStatus
    reason: str


@dataclass(frozen=True, slots=True, kw_only=True)
class Outcome:
    """A final journal move the workflow asks for (open, unknown, declined, failed, cancelled)."""

    to: TradeStatus
    event: str
    detail: Mapping[str, str] = field(default_factory=dict)
    fields: TradeFields | None = None


def _plan_detail(plan: OrderPlan) -> dict[str, str]:
    return {
        "qty": str(plan.qty),
        "leverage": str(plan.leverage),
        "entry": str(plan.entry_reference),
        "stop_loss": str(plan.stop_loss),
        "take_profit": str(plan.take_profit),
        "risk": str(plan.risk_amount),
    }


def _rejected_detail(rejected: Rejected) -> dict[str, str]:
    return {"reason": rejected.reason.value, "detail": rejected.detail}


@dataclass(frozen=True, slots=True, kw_only=True)
class RiskSources:
    """Where the risk gate's numbers come from: fresh from the exchange, day state from the DB."""

    market: MarketDataReader
    account: PositionReader
    risk_state: RiskContextReader

    async def read(self, symbol: str, now: datetime) -> tuple[RiskContext, InstrumentRules]:
        balance = await self.account.equity()
        open_symbols = frozenset(p.symbol for p in await self.account.positions())
        rules = await self.market.instrument(symbol)
        context = await self.risk_state.context(
            equity=balance.equity, day=business_date(now), open_symbols=open_symbols
        )
        return context, rules


@dataclass(frozen=True, slots=True, kw_only=True)
class PrepareTrade:
    """Risk gate, first pass: a rejected signal never reaches a human."""

    sources: RiskSources
    journal: TradeJournal
    limits: RiskLimits
    clock: Clock

    async def __call__(self, signal: Signal) -> Accepted | Refused:
        now = self.clock()
        context, rules = await self.sources.read(signal.symbol, now)
        result = evaluate_risk(signal, context, rules, self.limits)
        if isinstance(result, Rejected):
            trade_id = await self.journal.record_rejection(signal, result, now=now)
            return Refused(trade_id=trade_id, status=TradeStatus.REJECTED_BY_RISK, rejected=result)
        opened = await self.journal.open_signal(signal, now=now)
        if isinstance(opened, Rejected):
            # The losing row is already in the journal (`open_signal` wrote it).
            return Refused(trade_id=None, status=TradeStatus.REJECTED_BY_RISK, rejected=opened)
        await self.journal.record_event(opened, event="risk", detail=_plan_detail(result), now=now)
        return Accepted(trade_id=opened, plan=result)


@dataclass(frozen=True, slots=True, kw_only=True)
class RecheckAndSize:
    """Risk gate, second and deciding pass, after approval, on numbers read just now."""

    sources: RiskSources
    journal: TradeJournal
    limits: RiskLimits
    max_drift: Decimal
    clock: Clock

    async def __call__(
        self, trade_id: uuid.UUID, signal: Signal, approved_qty: Decimal | None = None
    ) -> Accepted | Refused:
        """`approved_qty` is the qty the human saw; the order never exceeds it (§4.1)."""
        now = self.clock()
        last_price = await self.sources.market.last_price(signal.symbol)
        context, rules = await self.sources.read(signal.symbol, now)
        result = self._decide(signal, last_price, context, rules)
        if isinstance(result, OrderPlan) and approved_qty is not None:
            result = _capped(result, approved_qty, self.limits)
        await self.journal.record_event(
            trade_id, event="approval", detail={"outcome": "approved"}, now=now
        )
        if isinstance(result, Rejected):
            status = (
                TradeStatus.CANCELLED_STALE
                if result.reason in STALE_REASONS
                else TradeStatus.REJECTED_BY_RISK
            )
            detail = {**_rejected_detail(result), "last_price": str(last_price)}
            fields = TradeFields(reject_reason=result.reason.value)
            try:
                await self.journal.transition(
                    trade_id, status, event="recheck", detail=detail, now=now, fields=fields
                )
            except InvalidTransition:
                # A retry after the first attempt committed its refusal: the journal is the answer.
                ended = await self.journal.status_of(trade_id)
                if ended not in STALE_OR_REJECTED:
                    raise
                status = ended
            return Refused(trade_id=trade_id, status=status, rejected=result)
        detail = {**_plan_detail(result), "last_price": str(last_price)}
        await self.journal.record_event(trade_id, event="recheck", detail=detail, now=now)
        return Accepted(trade_id=trade_id, plan=result)

    def _decide(
        self, signal: Signal, last_price: Decimal, context: RiskContext, rules: InstrumentRules
    ) -> OrderPlan | Rejected:
        # WATCH: kill switch xét TRƯỚC giá: lệnh bị chặn vì halted phải ghi đúng lý do `halted`.
        if context.halted:
            return Rejected(reason=RejectReason.HALTED, detail="kill switch is on")
        stale = recheck_before_order(signal, last_price, self.max_drift)
        if stale is not None:
            return stale
        # WATCH: giới hạn số lệnh/ngày ở đây đọc không khoá (xem domain/risk.py).
        # WATCH: size lại theo GIÁ MỚI (lệnh market khớp gần last_price), không theo entry của
        # tín hiệu; giới hạn ngày và vị thế mở cũng đọc mới, nên chạm giới hạn lúc chờ là bị chặn.
        return evaluate_risk(replace(signal, entry=last_price), context, rules, self.limits)


def _capped(plan: OrderPlan, approved_qty: Decimal, limits: RiskLimits) -> OrderPlan:
    """The plan with at most the approved qty (controller ruling, final review S1)."""
    # WATCH: giá trôi về phía SL làm size lần 2 LỚN hơn lúc duyệt (rủi ro tiền vẫn ≤ 1%, nhưng
    # lệnh gửi đi không phải lệnh người đã duyệt). Lấy min: chỉ có thể nhỏ hơn, không bao giờ lớn
    # hơn. qty đã duyệt đã nằm trên lưới qty_step và ≥ min_qty từ lần 1.
    if plan.qty <= approved_qty:
        return plan
    risk = approved_qty * per_unit_risk(plan.entry_reference, plan.stop_loss, limits)
    return replace(plan, qty=approved_qty, risk_amount=risk)


@dataclass(frozen=True, slots=True, kw_only=True)
class PlaceEntry:
    """Send the entry once. Called with NO_RETRY; an unknown outcome is raised for reconcile."""

    orders: OrderPlacer
    journal: TradeJournal
    clock: Clock

    async def __call__(self, trade_id: uuid.UUID, plan: OrderPlan) -> PlacedOrder | NotPlaced:
        """The order the exchange accepted, or why none was placed.

        Raises:
            OrderOutcomeUnknown: sent, outcome unknown; the trade stays `placing`. Never resend.
            InvalidTransition: not awaiting approval (e.g. a second call): nothing is sent.
        """
        client_order_id = entry_client_order_id(trade_id)
        try:
            await self._mark_placing(trade_id, plan, client_order_id)
        except TradingHalted as err:
            # Ruling Task 6: halted at the last moment is a risk rejection with reason `halted`.
            detail = {"reason": RejectReason.HALTED.value, "detail": str(err)}
            await self.journal.transition(
                trade_id,
                TradeStatus.REJECTED_BY_RISK,
                event="risk",
                detail=detail,
                now=self.clock(),
                fields=TradeFields(reject_reason=RejectReason.HALTED.value),
            )
            return NotPlaced(status=TradeStatus.REJECTED_BY_RISK, reason=RejectReason.HALTED)
        order = EntryOrder(
            symbol=plan.symbol,
            side=plan.side,
            qty=plan.qty,
            stop_loss=plan.stop_loss,
            take_profit=plan.take_profit,
            client_order_id=client_order_id,
        )
        try:
            placed = await self.orders.place_entry(order)
        except ExchangeRejected as err:
            reason = f"exchange_rejected:{err.code}" if err.code else "exchange_rejected"
            return await self._mark_failed(trade_id, reason, err.message)
        if not order_landed(placed):
            # WATCH: sàn trả lệnh "chết" không khớp gì mà không ném lỗi: không có vị thế; ghi
            # `failed` ngay ở đây để journal không kẹt ở `placing`.
            dead = f"order_{placed.status}"
            return await self._mark_failed(trade_id, dead, dead)
        detail = {"status": placed.status, "exchange_order_id": placed.exchange_order_id or ""}
        await self.journal.record_event(trade_id, event="order", detail=detail, now=self.clock())
        return placed

    async def _mark_placing(
        self, trade_id: uuid.UUID, plan: OrderPlan, client_order_id: str
    ) -> None:
        # WATCH: chuyển `placing` (và ghi client_order_id) TRƯỚC khi gửi. Đây cũng là chốt "chỉ
        # gửi một lần": lần gọi thứ hai gặp placing → placing, bị InvalidTransition chặn trước khi
        # chạm sàn. Kill switch bật thì transition ném TradingHalted dưới khoá halt_state.
        fields = TradeFields(
            client_order_id=client_order_id,
            qty=plan.qty,
            leverage=plan.leverage,
            stop_loss=plan.stop_loss,
            take_profit=plan.take_profit,
        )
        detail = {**_plan_detail(plan), "client_order_id": client_order_id, "state": "sending"}
        await self.journal.transition(
            trade_id,
            TradeStatus.PLACING,
            event="order",
            detail=detail,
            now=self.clock(),
            fields=fields,
        )

    async def _mark_failed(self, trade_id: uuid.UUID, reason: str, message: str) -> NotPlaced:
        await self.journal.transition(
            trade_id,
            TradeStatus.FAILED,
            event="order",
            detail={"state": "rejected", "reason": reason, "message": message},
            now=self.clock(),
            fields=TradeFields(reject_reason=reason),
        )
        return NotPlaced(status=TradeStatus.FAILED, reason=reason)


@dataclass(frozen=True, slots=True, kw_only=True)
class ReconcileOrder:
    """Look an order up by the id we chose. Never sends anything."""

    orders: OrderPlacer

    async def __call__(self, symbol: str, client_order_id: str) -> PlacedOrder:
        """Raises `OrderNotFoundYet` while the exchange has no such order (retry, do not resend)."""
        found = await self.orders.find_order(symbol, client_order_id)
        if found is None:
            message = f"no order {client_order_id} on {symbol} yet"
            raise OrderNotFoundYet(message)
        return found


@dataclass(frozen=True, slots=True, kw_only=True)
class VerifyStopLoss:
    account: PositionReader

    async def __call__(self, plan: OrderPlan) -> bool:
        """Whether the position carries the planned stop-loss on the exchange.

        Raises:
            PositionNotVisible: no position for the symbol yet (retry).
        """
        position = next(
            (p for p in await self.account.positions() if p.symbol == plan.symbol), None
        )
        if position is None:
            message = f"no position on {plan.symbol} yet"
            raise PositionNotVisible(message)
        # WATCH: so khớp chính xác bằng Decimal với SL đã làm tròn của kế hoạch; SL khác (hoặc
        # thiếu) đều là "không có SL đúng" và workflow đóng vị thế ngay.
        return position.side is plan.side and position.stop_loss == plan.stop_loss


@dataclass(frozen=True, slots=True, kw_only=True)
class CloseNow:
    """Emergency close of the whole position (NO_RETRY; unknown outcome is raised)."""

    orders: OrderPlacer

    async def __call__(self, trade_id: uuid.UUID, symbol: str) -> PlacedOrder | None:
        """The close order, or None when the exchange says there is no position to close."""
        try:
            return await self.orders.close_position(symbol, close_client_order_id(trade_id))
        except ExchangeRejected as err:
            if err.code == NO_POSITION_CODE:
                return None
            raise


@dataclass(frozen=True, slots=True, kw_only=True)
class RecordOutcome:
    journal: TradeJournal
    clock: Clock

    async def __call__(self, trade_id: uuid.UUID, outcome: Outcome) -> None:
        try:
            await self.journal.transition(
                trade_id,
                outcome.to,
                event=outcome.event,
                detail=outcome.detail,
                now=self.clock(),
                fields=outcome.fields,
            )
        except InvalidTransition:
            # An activity retried after its commit finds the trade already there: done.
            if await self.journal.status_of(trade_id) is not outcome.to:
                raise


# The reason a trade gets when its entry provably never left: `placing` was never committed.
NOT_SENT = "order_not_sent"


@dataclass(frozen=True, slots=True, kw_only=True)
class ResolveLostEntry:
    """End a trade whose entry nobody can find after the reconcile budget, from the DB's truth."""

    journal: TradeJournal
    clock: Clock

    async def __call__(self, trade_id: uuid.UUID, reason: str) -> TradeStatus:
        """The status the trade ends in.

        `awaiting_approval` → `cancelled_stale` (`order_not_sent`): `placing` commits before the
        send, so nothing was sent, and the move fences off a late `place_entry` (→ placing refused).
        `placing` → `unknown`: something may be on the exchange; a human looks.
        Anything else: already resolved (an activity retry, or another writer); returned as is.
        """
        # WATCH: mỗi bước là một transition có khoá dòng; bước đọc chỉ để chọn hướng. Nếu một
        # place_entry "zombie" kịp commit `placing` giữa lúc đọc và lúc khoá, transition sang
        # cancelled_stale bị từ chối và ta đọc lại, rồi đi nhánh `unknown`.
        if await self.journal.status_of(trade_id) is TradeStatus.AWAITING_APPROVAL and (
            await self._move(trade_id, TradeStatus.CANCELLED_STALE, NOT_SENT, reason)
        ):
            return TradeStatus.CANCELLED_STALE
        if await self.journal.status_of(trade_id) is TradeStatus.PLACING and (
            await self._move(trade_id, TradeStatus.UNKNOWN, reason, reason)
        ):
            return TradeStatus.UNKNOWN
        return await self.journal.status_of(trade_id)

    async def _move(self, trade_id: uuid.UUID, to: TradeStatus, reason: str, detail: str) -> bool:
        event = "order" if to is TradeStatus.CANCELLED_STALE else "alert"
        try:
            await self.journal.transition(
                trade_id,
                to,
                event=event,
                detail={"reason": reason, "detail": detail},
                now=self.clock(),
                fields=TradeFields(reject_reason=reason),
            )
        except InvalidTransition:
            return False
        return True


@dataclass(frozen=True, slots=True, kw_only=True)
class SetLeverage:
    orders: OrderPlacer

    async def __call__(self, symbol: str, leverage: int) -> None:
        await self.orders.set_leverage(symbol, leverage)


@dataclass(frozen=True, slots=True, kw_only=True)
class ReadKillSwitch:
    risk_state: RiskContextReader

    async def __call__(self) -> bool:
        return await self.risk_state.is_halted()


@dataclass(frozen=True, slots=True, kw_only=True)
class TradeUseCases:
    """Everything `TradeActivities` calls; built once by bootstrap."""

    prepare: PrepareTrade
    recheck: RecheckAndSize
    set_leverage: SetLeverage
    place: PlaceEntry
    reconcile: ReconcileOrder
    verify: VerifyStopLoss
    close: CloseNow
    record: RecordOutcome
    resolve_lost: ResolveLostEntry
    kill_switch: ReadKillSwitch
