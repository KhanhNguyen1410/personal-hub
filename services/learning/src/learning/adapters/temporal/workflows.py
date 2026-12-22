"""`MorningPlanWorkflow`: 07:00 Ho Chi Minh, summary, and an approval to move overdue tasks.

WATCH: code ở đây chạy lại khi replay. Không I/O, không `datetime.now()`, không `uuid4()`; đổi thứ
tự hay số activity của workflow đã chạy thì bọc bằng `workflow.patched(...)` và thu history mới.
"""

from dataclasses import dataclass
from datetime import date, timedelta
from typing import Final

from temporalio import workflow

# LEARN: sandbox của Temporal nạp lại module trong mỗi lần chạy workflow; module thuần (domain,
# hằng số) cho đi thẳng để khỏi nạp lại và để kiểu dữ liệu là cùng một class.
with workflow.unsafe.imports_passed_through():
    from hub_common.temporal.approval import (
        ApprovalActivities,
        ApprovalOutcome,
        ApprovalSpec,
        NotificationRequest,
        request_approval,
    )
    from hub_common.temporal.retry import OUTAGE_BUDGET, OUTAGE_TOLERANT
    from hub_common.temporal.time import business_date
    from learning.adapters.temporal.activities import MorningPlanActivities, RescheduleRequest
    from learning.domain.planning import (
        KEEP_DATES,
        MorningPlan,
        build_morning_plan,
        reschedule_title,
        summary_text,
    )

TASK_QUEUE: Final = "learning"
APPROVAL_KIND: Final = "learning.reschedule-overdue"
NOTIFY_EVENT: Final = "learning.morning_plan"
DEFAULT_APPROVAL_TTL: Final = timedelta(hours=2)
DB_TIMEOUT: Final = timedelta(seconds=30)
HTTP_TIMEOUT: Final = timedelta(seconds=15)


@dataclass(frozen=True, slots=True, kw_only=True)
class MorningPlanOptions:
    """Only for manual runs: the Schedule starts the workflow without arguments."""

    approval_ttl_seconds: int = int(DEFAULT_APPROVAL_TTL.total_seconds())


@dataclass(frozen=True, slots=True, kw_only=True)
class MorningPlanResult:
    date: date
    notified: bool
    approval: ApprovalOutcome | None
    rescheduled: int


@workflow.defn
class MorningPlanWorkflow:
    @workflow.run
    async def run(self, options: MorningPlanOptions | None = None) -> MorningPlanResult:
        options = options or MorningPlanOptions()
        # LEARN: workflow.now() là giờ của sự kiện trong history, nên replay ra cùng một ngày.
        today = business_date(workflow.now())
        tasks = await workflow.execute_activity_method(
            MorningPlanActivities.list_due_tasks,
            today,
            start_to_close_timeout=DB_TIMEOUT,
            schedule_to_close_timeout=OUTAGE_BUDGET,
            retry_policy=OUTAGE_TOLERANT,
        )
        plan = build_morning_plan(tasks, today)
        await _notify(f"Kế hoạch ngày {today:%d/%m}", summary_text(plan))
        if not plan.overdue:
            return MorningPlanResult(date=today, notified=True, approval=None, rescheduled=0)
        outcome = await request_approval(_approval_spec(plan, options))
        rescheduled = 0
        if outcome is ApprovalOutcome.APPROVED:
            rescheduled = await workflow.execute_activity_method(
                MorningPlanActivities.reschedule_tasks,
                RescheduleRequest(task_ids=tuple(task.id for task in plan.overdue), to=today),
                start_to_close_timeout=DB_TIMEOUT,
                schedule_to_close_timeout=OUTAGE_BUDGET,
                retry_policy=OUTAGE_TOLERANT,
            )
        else:
            await _notify(reschedule_title(len(plan.overdue)), KEEP_DATES)
        return MorningPlanResult(
            date=today, notified=True, approval=outcome, rescheduled=rescheduled
        )


def _approval_spec(plan: MorningPlan, options: MorningPlanOptions) -> ApprovalSpec:
    return ApprovalSpec(
        kind=APPROVAL_KIND,
        title=reschedule_title(len(plan.overdue)),
        details={
            "date": plan.today.isoformat(),
            "tasks": ", ".join(task.title for task in plan.overdue),
        },
        ttl=timedelta(seconds=options.approval_ttl_seconds),
    )


async def _notify(title: str, body: str) -> None:
    await workflow.execute_activity_method(
        ApprovalActivities.send_notification,
        NotificationRequest(event=NOTIFY_EVENT, title=title, body=body),
        start_to_close_timeout=HTTP_TIMEOUT,
        schedule_to_close_timeout=OUTAGE_BUDGET,
        retry_policy=OUTAGE_TOLERANT,
    )
