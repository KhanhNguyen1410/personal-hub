"""`TradeWorkflow`: risk gate → approval → recheck → place once → reconcile → verify stop-loss.

The order of the steps is a contract (plan-p4 Task 7, ADR-015): changing it for a workflow that
already ran needs `workflow.patched(...)` and a new recorded history.

WATCH: code ở đây chạy lại khi replay. Không I/O, không `datetime.now()`, không `uuid4()`.
WATCH: KHÔNG có nhánh nào gọi `place_entry` lần thứ hai. Đặt lệnh lỗi hay timeout thì chỉ tra
theo clOrdId; không thấy thì `unknown` + báo động cho người xem.
"""

import uuid
from dataclasses import dataclass
from datetime import timedelta
from typing import Final

from temporalio import workflow
from temporalio.common import RetryPolicy
from temporalio.exceptions import ActivityError

with workflow.unsafe.imports_passed_through():
    from hub_common.temporal.approval import (
        ApprovalActivities,
        ApprovalOutcome,
        ApprovalSpec,
        NotificationRequest,
        request_approval,
    )
    from hub_common.temporal.retry import (
        DB_WRITE,
        HTTP_CALL,
        NO_RETRY,
        OUTAGE_BUDGET,
        OUTAGE_TOLERANT,
    )
    from trading.adapters.temporal.activities import (
        NO_POSITION_REASON,
        LeverageRequest,
        OpenRequest,
        OrderPlanDTO,
        PlaceRequest,
        PlaceResult,
        Prepared,
        RecheckRequest,
        SignalDTO,
        TradeActivities,
        TradeNote,
    )
    from trading.application.trade import NOT_SENT
    from trading.domain.errors import ExchangeAuthFailed, ExchangeRejected
    from trading.domain.journal import TradeStatus
    from trading.domain.trade import entry_client_order_id, entry_title

TASK_QUEUE: Final = "trading"
APPROVAL_KIND: Final = "trading.entry"
NOTIFY_EVENT: Final = "trading.trade"
DEFAULT_APPROVAL_TTL_SECONDS: Final = 600
RISK_TIMEOUT: Final = timedelta(seconds=30)
ORDER_TIMEOUT: Final = timedelta(seconds=15)
# place_entry / emergency_close make up to ~5 exchange calls of `request_timeout_seconds` (10 s)
# each (read, send, three lookups). WATCH: quá ngắn thì Temporal bỏ activity giữa chừng và đi tra
# cứu 2 phút dù lệnh vẫn đang được gửi (vô hại nhưng chậm, và báo `unknown` oan nếu lệnh đi sau).
# Đổi timeout không đổi chuỗi command: history cũ vẫn replay được.
SEND_TIMEOUT: Final = timedelta(seconds=60)
DB_TIMEOUT: Final = timedelta(seconds=30)
NOTIFY_TIMEOUT: Final = timedelta(seconds=15)
# How long we keep looking for an order by its clOrdId before handing it to a human.
RECONCILE_BUDGET: Final = timedelta(minutes=2)
# WATCH: maximum_attempts=0 là thử VÔ HẠN; chỉ an toàn vì mọi lời gọi dùng policy này đều có
# `schedule_to_close_timeout=RECONCILE_BUDGET`: thời gian, không phải số lần, quyết định lúc dừng.
# Tra cứu không gửi gì nên thử nhiều lần là vô hại; dừng sớm thì có lệnh `unknown` oan.
RECONCILE: Final = RetryPolicy(
    initial_interval=timedelta(seconds=1),
    backoff_coefficient=2.0,
    maximum_interval=timedelta(seconds=10),
    maximum_attempts=0,
    # WATCH: sai khoá hay sàn từ chối thì tra lại không giúp gì; dừng ngay để cảnh báo không bị
    # trễ 2 phút. Temporal so khớp theo TÊN lớp exception.
    non_retryable_error_types=[ExchangeAuthFailed.__name__, ExchangeRejected.__name__],
)
APPROVAL_FAILED: Final = "approval_failed"
ORDER_NOT_FOUND: Final = "order_not_found"
UNKNOWN_CLOSE: Final = "không rõ"
CLOSED: Final = "đã đóng"
NOTHING_TO_CLOSE: Final = "không còn vị thế"
# WATCH: lệnh đóng bị huỷ/từ chối mà không khớp gì: vị thế KHÔNG SL vẫn còn trên sàn.
CLOSE_DEAD: Final = "lệnh đóng bị huỷ, vị thế còn"
# Close outcomes that leave a human with a possibly stopless position.
CLOSE_NEEDS_HUMAN: Final = frozenset({UNKNOWN_CLOSE, CLOSE_DEAD})
# `workflow.patched` ids (code review C10, C11); never rename them.
ALERT_WITHOUT_JOURNAL: Final = "trade-alert-when-journal-fails"
RECHECK_INVISIBLE_ENTRY: Final = "trade-recheck-invisible-entry"
NOT_WRITTEN: Final = " (không ghi được nhật ký)"
S = TradeStatus


@dataclass(frozen=True, slots=True, kw_only=True)
class TradeInput:
    signal: SignalDTO
    # The scan passes `TradingSettings.approval_ttl_seconds`; a workflow cannot read settings.
    approval_ttl_seconds: int = DEFAULT_APPROVAL_TTL_SECONDS


@dataclass(frozen=True, slots=True, kw_only=True)
class TradeResult:
    trade_id: str
    status: str
    reason: str | None


def trade_workflow_id(signal: SignalDTO) -> str:
    """`trading.trade.<SYMBOL>.<strategy>.<candle-open epoch>`: one workflow per signal."""
    return (
        f"trading.trade.{signal.symbol}.{signal.strategy}.{int(signal.candle_open_at.timestamp())}"
    )


@workflow.defn
class TradeWorkflow:
    @workflow.run
    async def run(self, input: TradeInput) -> TradeResult:
        signal = input.signal
        prepared = await _call(TradeActivities.prepare_trade, signal, HTTP_CALL, RISK_TIMEOUT)
        if prepared.plan is None or prepared.trade_id is None:
            await _notify(f"Bỏ qua tín hiệu {signal.symbol}: {prepared.rejected}", "info")
            return _ended(prepared.trade_id or "", S.REJECTED_BY_RISK, prepared.rejected)
        trade_id = prepared.trade_id
        spec = _approval_spec(trade_id, prepared.plan, signal.strategy, input.approval_ttl_seconds)
        outcome = await _approval(spec)
        if outcome != ApprovalOutcome.APPROVED:
            await _mark(TradeActivities.mark_declined, trade_id, outcome)
            return _ended(trade_id, S.DECLINED, outcome)
        rechecked = await self._recheck(
            RecheckRequest(trade_id=trade_id, signal=signal, approved_qty=prepared.plan.qty)
        )
        if rechecked.plan is None:
            await _notify(f"Huỷ lệnh {signal.symbol}: {rechecked.rejected}", "info")
            return _ended(trade_id, S(rechecked.status or S.REJECTED_BY_RISK), rechecked.rejected)
        return await self._enter(PlaceRequest(trade_id=trade_id, plan=rechecked.plan))

    async def _recheck(self, request: RecheckRequest) -> Prepared:
        """Risk gate pass 2; an exchange we cannot read now means: do not trade."""
        trade_id, signal = request.trade_id, request.signal
        # LEARN: thêm trường có mặc định vào payload không đổi chuỗi command, nên không cần
        # `workflow.patched`; history cũ (không có approved_qty) vẫn replay được.
        try:
            prepared = await _call(
                TradeActivities.recheck_and_size, request, HTTP_CALL, RISK_TIMEOUT
            )
            if prepared.plan is not None:
                leverage = LeverageRequest(symbol=signal.symbol, leverage=prepared.plan.leverage)
                await _call(TradeActivities.set_leverage, leverage, HTTP_CALL, ORDER_TIMEOUT)
        except ActivityError:
            # WATCH: không đọc được giá mới hay không đặt được đòn bẩy thì KHÔNG đặt lệnh;
            # huỷ để cặp tiền không bị giữ chỗ mãi ở `awaiting_approval`.
            reason = "recheck_failed"
            await _mark(TradeActivities.mark_cancelled, trade_id, reason)
            return Prepared(trade_id=trade_id, plan=None, rejected=reason, status=S.CANCELLED_STALE)
        return prepared

    async def _enter(self, request: PlaceRequest) -> TradeResult:
        trade_id = request.trade_id
        placed = await self._place_once(request)
        if placed is None:
            return await self._order_lost(trade_id)
        if placed.status == "halted":
            await _notify(f"Kill switch đang bật, không đặt lệnh {request.plan.symbol}", "warning")
            return _ended(trade_id, S.REJECTED_BY_RISK, placed.reason)
        if placed.status == "rejected":
            await _notify(f"Sàn từ chối lệnh {request.plan.symbol}: {placed.reason}", "warning")
            return _ended(trade_id, S.FAILED, placed.reason)
        return await self._verify(request, placed)

    async def _order_lost(self, trade_id: str) -> TradeResult:
        """Nobody found the entry within the budget: alert FIRST, then let the DB decide."""
        # WATCH: báo động trước khi ghi journal: ghi lỗi (DB chết) thì người vẫn được gọi.
        await _alert(f"Kiểm tra tay lệnh {_client_order_id(trade_id)}")
        note = TradeNote(trade_id=trade_id, reason=ORDER_NOT_FOUND)
        try:
            ended = await _call(TradeActivities.mark_order_lost, note, DB_WRITE, DB_TIMEOUT)
        except ActivityError:
            await _alert(f"Không ghi được nhật ký lệnh {_client_order_id(trade_id)}")
            return _ended(trade_id, S.UNKNOWN, ORDER_NOT_FOUND)
        status = S(ended)
        # `cancelled_stale` here means `placing` never committed: provably nothing was sent.
        reason = NOT_SENT if status is S.CANCELLED_STALE else ORDER_NOT_FOUND
        return _ended(trade_id, status, reason)

    async def _place_once(self, request: PlaceRequest) -> PlaceResult | None:
        """The entry's result, or None when nobody can tell whether it exists."""
        try:
            # WATCH: NO_RETRY: một lần gửi duy nhất. Activity ghi `placing` trước khi gửi.
            return await _call(TradeActivities.place_entry, request, NO_RETRY, SEND_TIMEOUT)
        except ActivityError:
            # WATCH: mọi lỗi ở đây (lỗi sàn, mất kết nối, worker chết, Temporal timeout) đều là
            # "không rõ". Chỉ TRA theo clOrdId; không có đường quay lại gửi lệnh.
            placed = await _reconcile(TradeActivities.reconcile_entry, request)
        if placed is not None and placed.status == "rejected":
            # Found dead with no fill: the journal is still `placing`.
            await _mark(TradeActivities.mark_failed, request.trade_id, placed.reason or "")
        return placed

    async def _verify(self, request: PlaceRequest, placed: PlaceResult) -> TradeResult:
        trade_id = request.trade_id
        try:
            has_stop = await _call(
                TradeActivities.verify_stop_loss, request, HTTP_CALL, ORDER_TIMEOUT
            )
        except ActivityError:
            return await self._not_visible(request, placed)
        if has_stop:
            opened = OpenRequest(
                trade_id=trade_id,
                exchange_order_id=placed.exchange_order_id,
                avg_price=placed.avg_price,
            )
            await _call(TradeActivities.mark_open, opened, DB_WRITE, DB_TIMEOUT)
            await _notify(f"Đã vào lệnh {request.plan.symbol} {request.plan.qty}", "info")
            return _ended(trade_id, S.OPEN, None)
        # WATCH: vị thế không có SL đúng trên sàn: đóng NGAY (NO_RETRY, tra theo clOrdId "x...").
        # Quy tắc này đúng cả khi đang halted: lệnh đóng reduce-only vô hại nếu kill switch đã
        # đóng rồi, còn kill switch có thể đã chết giữa chừng.
        closed = await self._close_now(request)
        if await _kill_switch_is_on():
            # Ghi `open` để sync ghi `closed` (còn vị thế thì sync khởi động vòng kill mới); chỉ
            # báo động khi không rõ lệnh đóng có tới sàn không.
            return await self._opened_then_killed(request, placed, close_outcome=closed)
        # Không halted: để `unknown` cho người xem; sync ghi `closed` khi vị thế đã hết.
        note = TradeNote(trade_id=trade_id, reason="stop_loss_missing")
        suffix = await _write_or_suffix(TradeActivities.mark_unknown, note)
        await _alert(f"Lệnh {_client_order_id(trade_id)} thiếu SL, đóng khẩn cấp: {closed}{suffix}")
        return _ended(trade_id, S.UNKNOWN, "stop_loss_missing")

    async def _not_visible(self, request: PlaceRequest, placed: PlaceResult) -> TradeResult:
        """The entry was accepted but no position shows: dead, closed by the kill, or unknown."""
        trade_id = request.trade_id
        # WATCH: `order/create` của Bybit là bất đồng bộ: lệnh `new` lúc đặt có thể bị huỷ ngay sau
        # đó. Tra lại TRƯỚC khi hỏi kill switch: ghi `open` cho một lệnh chết thì sync chờ mãi một
        # lần đóng không bao giờ có, và release bị chặn.
        if workflow.patched(RECHECK_INVISIBLE_ENTRY):
            found = await _reconcile(TradeActivities.reconcile_entry, request)
            if found is not None and found.status == "rejected":
                reason = f"order_{found.reason}"
                await _mark(TradeActivities.mark_failed, trade_id, reason)
                await _notify(f"Lệnh {request.plan.symbol} bị sàn huỷ: {reason}", "warning")
                return _ended(trade_id, S.FAILED, reason)
            placed = found or placed
        if await _kill_switch_is_on():
            return await self._opened_then_killed(request, placed)
        note = TradeNote(trade_id=trade_id, reason="position_not_visible")
        suffix = await _write_or_suffix(TradeActivities.mark_unknown, note)
        await _alert(f"Không thấy vị thế của lệnh {_client_order_id(trade_id)}{suffix}")
        return _ended(trade_id, S.UNKNOWN, "position_not_visible")

    async def _opened_then_killed(
        self, request: PlaceRequest, placed: PlaceResult, *, close_outcome: str | None = None
    ) -> TradeResult:
        """The kill switch closed the position before we could look: it filled and was closed."""
        # WATCH: DB báo halted thì vị thế biến mất là do kill switch đóng, không phải lỗi sàn.
        # Ghi `open` để sync ghi `closed` theo closed_pnl; `unknown` + critical ở đây là báo động
        # giả và chặn release. Không halted thì nhánh `unknown` ở trên vẫn đúng.
        opened = OpenRequest(
            trade_id=request.trade_id,
            exchange_order_id=placed.exchange_order_id,
            avg_price=placed.avg_price,
        )
        suffix = await _write_or_suffix(TradeActivities.mark_open, opened)
        symbol = request.plan.symbol
        if close_outcome in CLOSE_NEEDS_HUMAN:
            client_order_id = _client_order_id(request.trade_id)
            await _alert(
                f"Lệnh {client_order_id} thiếu SL khi kill switch bật: {close_outcome}{suffix}"
            )
        elif close_outcome == CLOSED:
            title = f"Lệnh {symbol} thiếu SL khi kill switch bật, đã đóng khẩn cấp{suffix}"
            await _notify(title, "info")
        else:
            await _notify(f"Lệnh {symbol} đã vào rồi bị kill switch đóng{suffix}", "info")
        return _ended(request.trade_id, S.OPEN, None)

    async def _close_now(self, request: PlaceRequest) -> str:
        try:
            closed: PlaceResult | None = await _call(
                TradeActivities.emergency_close, request, NO_RETRY, SEND_TIMEOUT
            )
        except ActivityError:
            closed = await _reconcile(TradeActivities.reconcile_close, request)
        if closed is None:
            return UNKNOWN_CLOSE
        if closed.status == "placed":
            return CLOSED
        # WATCH: chỉ `no_position` mới là "hết vị thế"; lệnh đóng chết không khớp (cancelled,
        # rejected, filled 0) nghĩa là vị thế vẫn còn và không có SL.
        return NOTHING_TO_CLOSE if closed.reason == NO_POSITION_REASON else CLOSE_DEAD


async def _kill_switch_is_on() -> bool:
    try:
        return await workflow.execute_activity_method(
            TradeActivities.is_halted, start_to_close_timeout=DB_TIMEOUT, retry_policy=DB_WRITE
        )
    except ActivityError:
        return False  # cannot tell: keep the cautious path (unknown + alert)


def _client_order_id(trade_id: str) -> str:
    # Parsing a UUID is deterministic; only `uuid.uuid4()` is banned in a workflow.
    return entry_client_order_id(uuid.UUID(trade_id))


def _ended(trade_id: str, status: TradeStatus, reason: str | None) -> TradeResult:
    return TradeResult(trade_id=trade_id, status=status.value, reason=reason)


async def _approval(spec: ApprovalSpec) -> str:
    """The approval outcome, or `approval_failed` when core stayed unreachable past its budget."""
    try:
        return (await request_approval(spec)).value
    except ActivityError:
        # WATCH: không hỏi được người duyệt thì coi như KHÔNG duyệt; kết thúc lệnh để cặp tiền
        # không bị giữ ở `awaiting_approval` khi workflow fail.
        return APPROVAL_FAILED


def _approval_spec(
    trade_id: str, plan: OrderPlanDTO, strategy: str, ttl_seconds: int
) -> ApprovalSpec:
    title = entry_title(plan.to_domain(), strategy=strategy)
    details = {
        "trade_id": trade_id,
        "symbol": plan.symbol,
        "side": plan.side,
        "strategy": strategy,
        "entry": plan.entry_reference,
        "stop_loss": plan.stop_loss,
        "take_profit": plan.take_profit,
        "qty": plan.qty,
        "risk": plan.risk_amount,
    }
    ttl = timedelta(seconds=ttl_seconds)
    return ApprovalSpec(kind=APPROVAL_KIND, title=title, details=details, ttl=ttl)


async def _call[T, R](
    activity: workflow.MethodAsyncSingleParam[TradeActivities, T, R],
    arg: T,
    retry: RetryPolicy,
    limit: timedelta,
) -> R:
    return await workflow.execute_activity_method(
        activity, arg, start_to_close_timeout=limit, retry_policy=retry
    )


async def _reconcile(
    activity: workflow.MethodAsyncSingleParam[TradeActivities, PlaceRequest, PlaceResult],
    request: PlaceRequest,
) -> PlaceResult | None:
    """Look the order up for up to `RECONCILE_BUDGET`; None when it never showed."""
    try:
        return await workflow.execute_activity_method(
            activity,
            request,
            start_to_close_timeout=ORDER_TIMEOUT,
            schedule_to_close_timeout=RECONCILE_BUDGET,
            retry_policy=RECONCILE,
        )
    except ActivityError:
        return None


async def _mark(
    activity: workflow.MethodAsyncSingleParam[TradeActivities, TradeNote, None],
    trade_id: str,
    reason: str,
) -> None:
    note = TradeNote(trade_id=trade_id, reason=reason)
    await workflow.execute_activity_method(
        activity, note, start_to_close_timeout=DB_TIMEOUT, retry_policy=DB_WRITE
    )


async def _write_or_suffix[T](
    activity: workflow.MethodAsyncSingleParam[TradeActivities, T, None], arg: T
) -> str:
    """Write the journal; when it cannot be written, "" becomes the words the alert must add."""
    # WATCH: báo động về vị thế có thể KHÔNG có SL phải đi kể cả khi Postgres chết. Journal còn
    # `placing`: sync đối soát nó sau 15 phút, khi DB sống lại.
    try:
        await _call(activity, arg, DB_WRITE, DB_TIMEOUT)
    except ActivityError:
        if not workflow.patched(ALERT_WITHOUT_JOURNAL):
            raise
        return NOT_WRITTEN
    return ""


async def _notify(title: str, severity: str) -> None:
    await workflow.execute_activity_method(
        ApprovalActivities.send_notification,
        NotificationRequest(event=NOTIFY_EVENT, title=title, severity=severity),
        start_to_close_timeout=NOTIFY_TIMEOUT,
        schedule_to_close_timeout=OUTAGE_BUDGET,
        retry_policy=OUTAGE_TOLERANT,
    )


async def _alert(title: str) -> None:
    await _notify(title, "critical")
