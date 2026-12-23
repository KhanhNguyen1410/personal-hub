"""`ScanWorkflow`, `SyncWorkflow` and `KillSwitchWorkflow`: three small loops around activities,
and `NotifyWorkflow`, the child that delivers what the last two have to say.

WATCH: code ở đây chạy lại khi replay: không I/O, không `datetime.now()`, không `uuid4()`.
WATCH: không có activity đặt lệnh VÀO nào ở đây; kill switch chỉ huỷ và đóng.
"""

from dataclasses import dataclass, field
from datetime import timedelta
from typing import Final

from temporalio import workflow
from temporalio.common import WorkflowIDReusePolicy
from temporalio.exceptions import ActivityError, ApplicationError, WorkflowAlreadyStartedError

with workflow.unsafe.imports_passed_through():
    from hub_common.temporal.approval import ApprovalActivities, NotificationRequest
    from hub_common.temporal.retry import HTTP_CALL, NO_RETRY, OUTAGE_BUDGET, OUTAGE_TOLERANT
    from trading.adapters.temporal.activities import PlaceResult
    from trading.adapters.temporal.ops_activities import (
        KillCloseRequest,
        KillSwitchActivities,
        ScanActivities,
        SyncActivities,
    )
    from trading.adapters.temporal.workflows import (
        DEFAULT_APPROVAL_TTL_SECONDS,
        NOTIFY_TIMEOUT,
        ORDER_TIMEOUT,
        RECONCILE,
        RECONCILE_BUDGET,
        SEND_TIMEOUT,
        TradeInput,
        TradeWorkflow,
        trade_workflow_id,
    )
    from trading.domain.errors import ExchangeAuthFailed, ExchangeRejected, ExchangeUnavailable

SCAN_TIMEOUT: Final = timedelta(seconds=60)
SYNC_TIMEOUT: Final = timedelta(seconds=60)
KILL_CHECKS: Final = 3
KILL_MAX_SCAN_FAILURES: Final = 3
KILL_CHECK_INTERVAL: Final = timedelta(seconds=5)
SYNC_EVENT: Final = "trading.sync"
KILL_EVENT: Final = "trading.kill-switch"
RUN_ID_CHARS: Final = 8
# `workflow.patched` id (final review S3): runs started before it reconcile every close failure.
SKIP_RECONCILE_WHEN_NOT_SENT: Final = "kill-close-skip-reconcile-when-not-sent"
# Code review C1, C3: runs started before it send their notifications themselves.
NOTIFY_IN_CHILD: Final = "ops-notify-in-child"

# Temporal reports an activity's exception by its class NAME.
NOT_SENT_ERRORS: Final = frozenset(
    {ExchangeRejected.__name__, ExchangeAuthFailed.__name__, ExchangeUnavailable.__name__}
)


def kill_switch_workflow_id(halt_id: str) -> str:
    """`trading.kill-switch.<halt id>`: one workflow per halt, however often the API is called."""
    return f"trading.kill-switch.{halt_id}"


def notify_workflow_id(workflow_id: str, run_id: str) -> str:
    """The child that delivers one run's notifications; the run id keeps two runs apart."""
    return f"{workflow_id}.notify.{run_id}"


@dataclass(frozen=True, slots=True, kw_only=True)
class ScanInput:
    # A workflow cannot read settings: the Schedule hands the TTL in.
    approval_ttl_seconds: int = DEFAULT_APPROVAL_TTL_SECONDS


@dataclass(frozen=True, slots=True, kw_only=True)
class ScanResult:
    signals: int
    started: list[str]


@dataclass(frozen=True, slots=True, kw_only=True)
class SyncResult:
    closed: int


@dataclass(frozen=True, slots=True, kw_only=True)
class KillSwitchResult:
    cancelled: int
    closed: list[str] = field(default_factory=list)
    clean: bool = False


@workflow.defn
class ScanWorkflow:
    @workflow.run
    async def run(self, input: ScanInput | None = None) -> ScanResult:
        ttl = (input or ScanInput()).approval_ttl_seconds
        signals = await workflow.execute_activity_method(
            ScanActivities.scan_market, start_to_close_timeout=SCAN_TIMEOUT, retry_policy=HTTP_CALL
        )
        started: list[str] = []
        for signal in signals:
            workflow_id = trade_workflow_id(signal)
            try:
                # WATCH: ABANDON để lệnh sống tiếp sau khi scan xong; REJECT_DUPLICATE để chạy bù
                # (hay hai lần scan) không bao giờ mở lại workflow của một nến đã xử lý.
                await workflow.start_child_workflow(
                    TradeWorkflow.run,
                    TradeInput(signal=signal, approval_ttl_seconds=ttl),
                    id=workflow_id,
                    parent_close_policy=workflow.ParentClosePolicy.ABANDON,
                    id_reuse_policy=WorkflowIDReusePolicy.REJECT_DUPLICATE,
                )
            except WorkflowAlreadyStartedError:
                continue
            started.append(workflow_id)
        return ScanResult(signals=len(signals), started=started)


@workflow.defn
class NotifyWorkflow:
    """Delivers one run's notifications, for as long as `OUTAGE_BUDGET` each, on its own time."""

    @workflow.run
    async def run(self, notes: list[NotificationRequest]) -> int:
        """How many notes core accepted.

        Tries every note, then ends Failed if any was lost, so the loss shows in Temporal. The
        parent does not wait for this child and is not affected.
        """
        lost = 0
        for note in notes:
            try:
                await _notify(note.event, note.title, note.severity)
            except ActivityError:
                # One note core refuses (4xx) must not drop the ones after it.
                workflow.logger.error("notification not delivered: %s", note.title)
                lost += 1
        if lost:
            message = f"{lost} of {len(notes)} notifications not delivered"
            raise ApplicationError(message, type="NotificationsLost")
        return len(notes)


@workflow.defn
class SyncWorkflow:
    @workflow.run
    async def run(self) -> SyncResult:
        report = await workflow.execute_activity_method(
            SyncActivities.sync_account, start_to_close_timeout=SYNC_TIMEOUT, retry_policy=HTTP_CALL
        )
        await _hand_over(
            [
                NotificationRequest(event=SYNC_EVENT, title=note.title, severity=note.severity)
                for note in report.notes
            ]
        )
        return SyncResult(closed=report.closed)


@workflow.defn
class KillSwitchWorkflow:
    @workflow.run
    async def run(self, halt_id: str) -> KillSwitchResult:
        run = workflow.info().run_id.replace("-", "")[:RUN_ID_CHARS]
        closed: list[str] = []
        cancelled = await _cancel_all()
        looks = _Looks()
        await looks.scan()
        attempt = 0
        # WATCH: một lần quét lỗi (sàn không trả lời) không bỏ vòng; vẫn đóng các symbol đã biết
        # và quét lại sau 5 s. Quét lỗi không tính vào KILL_CHECKS nhưng có trần riêng, để vòng
        # lặp luôn dừng.
        while not looks.clean and attempt < KILL_CHECKS and looks.failed < KILL_MAX_SCAN_FAILURES:
            if looks.symbols:
                attempt += 1
            for symbol in looks.symbols:
                request = KillCloseRequest(halt_id=halt_id, symbol=symbol, run=run, attempt=attempt)
                if await _close(request) and symbol not in closed:
                    closed.append(symbol)
            await _settle()
            await workflow.sleep(KILL_CHECK_INTERVAL)
            await looks.scan()
        # Orders that appeared during the run go too; a position's own stop-loss never does (C8).
        late = await _cancel_all()
        cancel_ok = cancelled is not None and late is not None
        total = (cancelled or 0) + (late or 0)
        clean = looks.clean and cancel_ok
        await _summary(total, closed, clean=clean, scans_failed=looks.failed)
        return KillSwitchResult(cancelled=total, closed=closed, clean=clean)


class _Looks:
    """What the last successful scan saw, and how many scans failed on the way."""

    def __init__(self) -> None:
        self.symbols: list[str] = []
        self.clean = False  # until a scan says so: an unread exchange is not a clean one
        self.failed = 0

    async def scan(self) -> None:
        try:
            state = await workflow.execute_activity_method(
                KillSwitchActivities.scan,
                start_to_close_timeout=ORDER_TIMEOUT,
                retry_policy=HTTP_CALL,
            )
        except ActivityError:
            self.failed += 1
            self.clean = False  # keep the last known symbols: they still need closing
            return
        self.symbols, self.clean = state.symbols, state.clean


async def _cancel_all() -> int | None:
    """Orders cancelled, or None when the exchange would not (the closes still go ahead)."""
    try:
        return await workflow.execute_activity_method(
            KillSwitchActivities.cancel_all,
            start_to_close_timeout=ORDER_TIMEOUT,
            retry_policy=HTTP_CALL,
        )
    except ActivityError:
        return None


async def _settle() -> None:
    try:
        await workflow.execute_activity_method(
            KillSwitchActivities.settle,
            start_to_close_timeout=ORDER_TIMEOUT,
            retry_policy=HTTP_CALL,
        )
    except ActivityError:
        return  # the next scan still sees the trade as `placing`: not clean


async def _close(request: KillCloseRequest) -> bool:
    """Whether a close of the position was accepted or found. Never an entry."""
    try:
        # WATCH: NO_RETRY. Lỗi hay timeout thì chỉ TRA theo clOrdId; không thấy thì vòng sau gửi
        # lệnh đóng mới với id mới (an toàn: reduce-only chỉ đóng vị thế hiện có; hết vị thế thì
        # adapter trả `no_position`).
        placed: PlaceResult | None = await workflow.execute_activity_method(
            KillSwitchActivities.close,
            request,
            start_to_close_timeout=SEND_TIMEOUT,
            retry_policy=NO_RETRY,
        )
    except ActivityError as err:
        # Older runs looked up every failure; keep that path for their replay.
        if _sent_nothing(err) and workflow.patched(SKIP_RECONCILE_WHEN_NOT_SENT):
            return False  # the next round sends a new close under a new id
        placed = await _reconcile_close(request)
    return placed is not None and placed.status == "placed"


def _sent_nothing(err: ActivityError) -> bool:
    """Whether the close's failure proves no order reached the exchange."""
    # WATCH: chỉ những lỗi chắc chắn CHƯA có lệnh: sàn từ chối, sai khoá, hoặc đọc vị thế lỗi
    # trước khi gửi (adapter đổi mọi lỗi SAU khi gửi thành OrderOutcomeUnknown). Timeout, worker
    # chết, lỗi lạ: vẫn tra theo clOrdId. Nhầm ở đây cũng vô hại: vòng sau chỉ gửi reduce-only.
    cause = err.cause
    return isinstance(cause, ApplicationError) and cause.type in NOT_SENT_ERRORS


async def _reconcile_close(request: KillCloseRequest) -> PlaceResult | None:
    try:
        return await workflow.execute_activity_method(
            KillSwitchActivities.reconcile_close,
            request,
            start_to_close_timeout=ORDER_TIMEOUT,
            schedule_to_close_timeout=RECONCILE_BUDGET,
            retry_policy=RECONCILE,
        )
    except ActivityError:
        return None


async def _hand_over(notes: list[NotificationRequest]) -> None:
    """Give the notes to a child that outlives this run, and do not wait for them."""
    # WATCH: core chết thì gửi thông báo thử lại tới 1 giờ. Chờ ở đây là giữ workflow "đang chạy":
    # Schedule sync (overlap SKIP) ngừng chạy, và gọi lại kill switch chỉ nhập vào vòng đã xong việc
    # chứ không đóng thêm gì. Child ABANDON gửi tiếp một mình; thông báo muộn chứ không mất.
    if not notes:
        return
    if not workflow.patched(NOTIFY_IN_CHILD):
        for note in notes:
            await _notify(note.event, note.title, note.severity)
        return
    info = workflow.info()
    await workflow.start_child_workflow(
        NotifyWorkflow.run,
        notes,
        id=notify_workflow_id(info.workflow_id, info.run_id),
        parent_close_policy=workflow.ParentClosePolicy.ABANDON,
    )


async def _summary(cancelled: int, closed: list[str], *, clean: bool, scans_failed: int) -> None:
    state = "sạch" if clean else "CHƯA SẠCH, kiểm tra tay trên sàn"
    what = ", ".join(closed) or "không vị thế nào"
    title = f"Kill switch: huỷ {cancelled} lệnh, đóng {what}; {state}"
    if scans_failed:
        title += f" ({scans_failed} lần quét sàn lỗi)"
    # A scan that failed is a critical event even when a later one recovered.
    severity = "warning" if clean and not scans_failed else "critical"
    await _hand_over([NotificationRequest(event=KILL_EVENT, title=title, severity=severity)])


async def _notify(event: str, title: str, severity: str) -> None:
    await workflow.execute_activity_method(
        ApprovalActivities.send_notification,
        NotificationRequest(event=event, title=title, severity=severity),
        start_to_close_timeout=NOTIFY_TIMEOUT,
        schedule_to_close_timeout=OUTAGE_BUDGET,
        retry_policy=OUTAGE_TOLERANT,
    )
