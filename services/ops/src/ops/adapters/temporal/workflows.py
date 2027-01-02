"""`HealthCheckWorkflow` looks every minute; `RecoverWorkflow` asks, restarts and records.

WATCH: code ở đây chạy lại khi replay: không I/O, không `datetime.now()`, không `uuid.uuid4()`.
WATCH: `run_playbook` không bao giờ được gửi lại sau khi mất câu trả lời: chỉ đi kiểm.
"""

from dataclasses import dataclass
from datetime import timedelta
from typing import Final

from temporalio import workflow
from temporalio.common import WorkflowIDReusePolicy
from temporalio.exceptions import ActivityError, WorkflowAlreadyStartedError

with workflow.unsafe.imports_passed_through():
    from hub_common.temporal.approval import (
        CALL_TIMEOUT,
        ApprovalActivities,
        ApprovalOutcome,
        ApprovalSpec,
        NotificationRequest,
        ask_approval,
    )
    from hub_common.temporal.retry import HTTP_CALL, NO_RETRY, OUTAGE_BUDGET, OUTAGE_TOLERANT
    from ops.adapters.temporal.activities import (
        IncidentUpdate,
        OpenIncidentRequest,
        OpsActivities,
        PlaybookAnswer,
        PlaybookOrder,
    )
    from ops.application.incidents import IncidentStatus, RunStatus
    from ops.domain.recovery import NextStep, next_step

TASK_QUEUE: Final = "ops"
# `hub_restart` on the host looks for exactly this kind and `details.service` (ADR-022).
APPROVAL_KIND: Final = "ops.restart-service"
RECOVERY_EVENT: Final = "ops.recovery"

CHECK_TIMEOUT: Final = timedelta(seconds=30)
STORE_TIMEOUT: Final = timedelta(seconds=15)
PROBE_TIMEOUT: Final = timedelta(seconds=15)
# More than `RunnerSocket` waits (190 s): the activity then ends with an answer, not a timeout.
RUN_TIMEOUT: Final = timedelta(seconds=200)
BUSY_PAUSE: Final = timedelta(seconds=60)
# A worker that starts again needs a moment to poll: 12 looks, 15 s apart, is 3 minutes.
BACK_CHECKS: Final = 12
BACK_PAUSE: Final = timedelta(seconds=15)
QUIET_PAUSE: Final = timedelta(minutes=5)

NOT_APPROVED: Final = {
    ApprovalOutcome.REJECTED: IncidentStatus.DECLINED,
    ApprovalOutcome.EXPIRED: IncidentStatus.EXPIRED,
}
OVER: Final = frozenset({IncidentStatus.RESTARTED, IncidentStatus.RECOVERED})


def recover_workflow_id(service: str) -> str:
    """One id per service: it is what allows a service only one open request at a time."""
    return f"ops.recover.{service}"


@dataclass(frozen=True, slots=True, kw_only=True)
class HealthCheckInput:
    # A workflow cannot read settings: the Schedule hands them in.
    approval_ttl_seconds: int
    ask_again_seconds: int


@dataclass(frozen=True, slots=True, kw_only=True)
class RecoverInput:
    service: str
    detail: str
    since: str
    approval_ttl_seconds: int
    ask_again_seconds: int


@dataclass(frozen=True, slots=True, kw_only=True)
class _Verdict:
    status: IncidentStatus
    approval_id: str | None = None


@workflow.defn
class HealthCheckWorkflow:
    @workflow.run
    async def run(self, input: HealthCheckInput) -> list[str]:
        """The services whose recovery this check started."""
        down = await workflow.execute_activity_method(
            OpsActivities.check_components_activity,
            start_to_close_timeout=CHECK_TIMEOUT,
            retry_policy=HTTP_CALL,
        )
        started: list[str] = []
        for found in down:
            try:
                # ABANDON: the recovery waits for a person, far longer than this check lives.
                await workflow.start_child_workflow(
                    RecoverWorkflow.run,
                    RecoverInput(
                        service=found.service,
                        detail=found.problem,
                        since=found.since,
                        approval_ttl_seconds=input.approval_ttl_seconds,
                        ask_again_seconds=input.ask_again_seconds,
                    ),
                    id=recover_workflow_id(found.service),
                    parent_close_policy=workflow.ParentClosePolicy.ABANDON,
                    id_reuse_policy=WorkflowIDReusePolicy.ALLOW_DUPLICATE,
                )
            except WorkflowAlreadyStartedError:
                continue
            started.append(found.service)
        return started


@workflow.defn
class RecoverWorkflow:
    @workflow.run
    async def run(self, input: RecoverInput) -> str:
        """Ask, restart, check. Returns the final `IncidentStatus`."""
        # LEARN: workflow.uuid4() cho cùng giá trị khi replay và khi activity thử lại, nên mở sự cố
        # hai lần vẫn chỉ có một dòng. uuid.uuid4() thì mỗi lần một khác.
        incident_id = str(workflow.uuid4())
        await workflow.execute_activity_method(
            OpsActivities.open_incident_activity,
            OpenIncidentRequest(
                incident_id=incident_id,
                service=input.service,
                detail=input.detail,
                workflow_id=workflow.info().workflow_id,
            ),
            start_to_close_timeout=STORE_TIMEOUT,
            schedule_to_close_timeout=OUTAGE_BUDGET,
            retry_policy=OUTAGE_TOLERANT,
        )
        verdict = await _ask_and_restart(input, incident_id)
        over = verdict.status in OVER
        await _record(incident_id, verdict, closed=over)
        await _tell(input.service, verdict.status)
        if not over:
            await _leave_alone(input)
            await _record(incident_id, verdict, closed=True)
        return verdict.status.value


async def _ask_and_restart(input: RecoverInput, incident_id: str) -> _Verdict:
    spec = ApprovalSpec(
        kind=APPROVAL_KIND,
        title=f"Khởi động lại {input.service}?",
        details={"service": input.service, "problem": input.detail, "since": input.since},
        ttl=timedelta(seconds=input.approval_ttl_seconds),
    )
    try:
        decision = await ask_approval(spec)
    except ActivityError:
        # WATCH: để workflow lỗi ở đây thì phút sau lại có sự cố mới, và cứ thế mỗi phút một dòng.
        workflow.logger.error("could not ask about %s", input.service)
        return _Verdict(status=IncidentStatus.FAILED)
    if decision.outcome in NOT_APPROVED:
        return _Verdict(status=NOT_APPROVED[decision.outcome], approval_id=decision.id)
    approved = _Verdict(status=IncidentStatus.RESTARTING, approval_id=decision.id)
    await _record(incident_id, approved, closed=False)
    order = PlaybookOrder(incident_id=incident_id, service=input.service, approval_id=decision.id)
    return _Verdict(status=await _restart(order), approval_id=decision.id)


async def _restart(order: PlaybookOrder) -> IncidentStatus:
    """Carry out an approved restart, unless the service is back or the host stays busy."""
    busy_answers = 0
    while True:
        try:
            still_down = await _is_down(order.service)
        except ActivityError:
            return IncidentStatus.FAILED  # nothing is known: do not restart what may be alive
        step = next_step(still_down=still_down, busy_answers=busy_answers)
        if step is NextStep.RECOVERED:
            return IncidentStatus.RECOVERED
        if step is NextStep.GIVE_UP:
            return IncidentStatus.FAILED
        answer = await _run_playbook(order)
        if answer is None or answer.status != RunStatus.BUSY:
            break
        busy_answers += 1
        await workflow.sleep(BUSY_PAUSE)
    if not await _is_back(order.service):
        return IncidentStatus.FAILED
    # A host that refused did nothing: the service came back by itself.
    refused = answer is not None and answer.status == RunStatus.REFUSED
    return IncidentStatus.RECOVERED if refused else IncidentStatus.RESTARTED


async def _run_playbook(order: PlaybookOrder) -> PlaybookAnswer | None:
    """The answer of the host, or None when it was lost: the restart may have happened."""
    try:
        return await workflow.execute_activity_method(
            OpsActivities.run_playbook_activity,
            order,
            start_to_close_timeout=RUN_TIMEOUT,
            retry_policy=NO_RETRY,
        )
    except ActivityError:
        return None


async def _is_down(service: str) -> bool:
    return await workflow.execute_activity_method(
        OpsActivities.is_down_activity,
        service,
        start_to_close_timeout=PROBE_TIMEOUT,
        retry_policy=HTTP_CALL,
    )


async def _seems_down(service: str) -> bool:
    """For the waits: a look that failed proves nothing, so go on waiting."""
    try:
        return await _is_down(service)
    except ActivityError:
        return True


async def _is_back(service: str) -> bool:
    for _ in range(BACK_CHECKS):
        if not await _seems_down(service):
            return True
        await workflow.sleep(BACK_PAUSE)
    return False


async def _leave_alone(input: RecoverInput) -> None:
    """Wait until the service is back, or until it is time to ask again.

    While this run lives, its workflow id keeps the next check from asking.
    """
    deadline = workflow.now() + timedelta(seconds=input.ask_again_seconds)
    while (left := deadline - workflow.now()) > timedelta(0):
        await workflow.sleep(min(left, QUIET_PAUSE))
        if not await _seems_down(input.service):
            return


async def _record(incident_id: str, verdict: _Verdict, *, closed: bool) -> None:
    await workflow.execute_activity_method(
        OpsActivities.record_incident_activity,
        IncidentUpdate(
            incident_id=incident_id,
            status=verdict.status,
            approval_id=verdict.approval_id,
            closed=closed,
        ),
        start_to_close_timeout=STORE_TIMEOUT,
        schedule_to_close_timeout=OUTAGE_BUDGET,
        retry_policy=OUTAGE_TOLERANT,
    )


async def _tell(service: str, status: IncidentStatus) -> None:
    """Tell the Hub how an approved restart ended. The other outcomes are the person's own."""
    if status is IncidentStatus.RESTARTED:
        title, severity = f"{service} đã chạy lại", "info"
    elif status is IncidentStatus.FAILED:
        title, severity = f"Không khởi động lại được {service}, cần xem bằng tay", "critical"
    else:
        return
    try:
        await workflow.execute_activity_method(
            ApprovalActivities.send_notification,
            NotificationRequest(event=RECOVERY_EVENT, title=title, severity=severity),
            start_to_close_timeout=CALL_TIMEOUT,
            schedule_to_close_timeout=OUTAGE_BUDGET,
            retry_policy=OUTAGE_TOLERANT,
        )
    except ActivityError:
        # The incident is on the page already; a lost message must not fail the recovery.
        workflow.logger.error("notification not delivered: %s", title)
