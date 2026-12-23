"""Workflows and activities that show which request id reaches an activity, and how it fails."""

from dataclasses import dataclass, field
from datetime import timedelta
from typing import Any

from temporalio import activity, workflow
from temporalio.common import RetryPolicy
from temporalio.exceptions import ApplicationError

with workflow.unsafe.imports_passed_through():
    import structlog

    from hub_common.correlation import request_id_var
    from hub_common.temporal.retry import NO_RETRY, PermanentActivityError

ACTIVITY_TIMEOUT = timedelta(seconds=5)
FAST = timedelta(milliseconds=1)

log = structlog.get_logger()


class FlakyDependencyError(Exception):
    """What the failing activity raises; tests look for this exact type."""


@dataclass(slots=True)
class ContextProbe:
    """Activities that record the id they run under."""

    seen: list[tuple[str, str | None]] = field(default_factory=list)

    @activity.defn
    async def record_id(self, where: str) -> str | None:
        self.seen.append((where, request_id_var.get()))
        log.info("probe_ran", where=where)
        return request_id_var.get()


@activity.defn
async def always_fails(kind: str) -> None:
    if kind == "permanent":
        raise PermanentActivityError(kind)
    if kind == "non_retryable":
        raise ApplicationError(kind, non_retryable=True)
    raise FlakyDependencyError(kind)


@workflow.defn
class ChildWorkflow:
    @workflow.run
    async def run(self) -> None:
        await workflow.execute_activity(
            "record_id", "child", start_to_close_timeout=ACTIVITY_TIMEOUT, retry_policy=NO_RETRY
        )


@workflow.defn
class ParentWorkflow:
    @workflow.run
    async def run(self) -> str:
        await workflow.execute_activity(
            "record_id", "parent", start_to_close_timeout=ACTIVITY_TIMEOUT, retry_policy=NO_RETRY
        )
        await workflow.execute_child_workflow(ChildWorkflow.run)
        return workflow.info().run_id


@workflow.defn
class FailingWorkflow:
    @workflow.run
    async def run(self, kind: str, attempts: int) -> Any:
        return await workflow.execute_activity(
            always_fails,
            kind,
            start_to_close_timeout=ACTIVITY_TIMEOUT,
            retry_policy=RetryPolicy(
                initial_interval=FAST,
                backoff_coefficient=1.0,
                maximum_attempts=attempts,
                non_retryable_error_types=[PermanentActivityError.__name__],
            ),
        )
