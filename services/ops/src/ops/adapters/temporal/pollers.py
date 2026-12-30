"""`WorkerProbe` on Temporal: when did a worker last ask for work (ADR-023)."""

from datetime import UTC, datetime, timedelta
from typing import Final

from temporalio.api.enums.v1 import TaskQueueType
from temporalio.api.taskqueue.v1 import TaskQueue
from temporalio.api.workflowservice.v1 import DescribeTaskQueueRequest
from temporalio.client import Client
from temporalio.service import RPCError

from ops.application.errors import ProbeUnavailable

RPC_TIMEOUT: Final = timedelta(seconds=5)
KINDS: Final = (
    TaskQueueType.TASK_QUEUE_TYPE_WORKFLOW,
    TaskQueueType.TASK_QUEUE_TYPE_ACTIVITY,
)


class TemporalPollers:
    def __init__(self, client: Client) -> None:
        self._client = client

    async def last_poll(self, task_queue: str) -> datetime | None:
        polls = [await self._newest(task_queue, kind) for kind in KINDS]
        seen = [poll for poll in polls if poll is not None]
        # A worker that takes only one kind of work leaves every workflow hanging.
        return min(seen) if len(seen) == len(KINDS) else None

    async def _newest(self, task_queue: str, kind: TaskQueueType.ValueType) -> datetime | None:
        request = DescribeTaskQueueRequest(
            namespace=self._client.namespace,
            task_queue=TaskQueue(name=task_queue),
            task_queue_type=kind,
        )
        try:
            answer = await self._client.workflow_service.describe_task_queue(
                request, timeout=RPC_TIMEOUT
            )
        # The SDK reports a connection it cannot open as a bare RuntimeError (see hub_common).
        except (RPCError, RuntimeError) as err:
            message = f"Temporal did not describe the task queue {task_queue}"
            raise ProbeUnavailable(message) from err
        # WATCH: worker đã chết còn nằm trong danh sách này vài phút, nên phải nhìn giờ poll, không
        # được chỉ nhìn danh sách rỗng hay không.
        polls = [poller.last_access_time.ToDatetime(tzinfo=UTC) for poller in answer.pollers]
        return max(polls, default=None)
