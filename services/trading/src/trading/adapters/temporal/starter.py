"""Start `KillSwitchWorkflow` from the API: lazily, bounded, and safe to call again."""

import asyncio
import uuid
from collections.abc import Awaitable, Callable
from datetime import timedelta
from typing import Final

from temporalio.client import Client, WorkflowExecutionStatus
from temporalio.common import WorkflowIDConflictPolicy, WorkflowIDReusePolicy
from temporalio.service import RPCError, RPCStatusCode

from hub_common.temporal.client import TemporalUnavailable
from trading.adapters.temporal.ops_workflows import KillSwitchWorkflow, kill_switch_workflow_id
from trading.adapters.temporal.workflows import TASK_QUEUE
from trading.domain.errors import KillSwitchNotStarted

START_TIMEOUT: Final = timedelta(seconds=10)


class TemporalKillSwitchStarter:
    """`KillSwitchStarter` on a Temporal client that is opened on first use.

    LEARN: API không kết nối Temporal lúc khởi động. Temporal chết thì API vẫn lên, vẫn ghi
    `halted` rồi trả 503; kết nối lười là điều kiện của điều đó.
    """

    def __init__(
        self, client_factory: Callable[[], Awaitable[Client]], timeout: timedelta = START_TIMEOUT
    ) -> None:
        self._factory = client_factory
        self._timeout = timeout
        self._client: Client | None = None

    async def start(self, halt_id: uuid.UUID) -> str:
        """Start (or find the running) `trading.kill-switch.<halt id>` and return its id.

        Raises:
            KillSwitchNotStarted: Temporal could not be reached in time. Other errors are bugs.
        """
        workflow_id = kill_switch_workflow_id(str(halt_id))
        try:
            async with asyncio.timeout(self._timeout.total_seconds()):
                client = await self._connected()
                # USE_EXISTING: a call while it runs joins it; ALLOW_DUPLICATE: a call after a
                # "not clean" run starts the next run (its close ids differ: they carry the run id).
                await client.start_workflow(
                    KillSwitchWorkflow.run,
                    str(halt_id),
                    id=workflow_id,
                    task_queue=TASK_QUEUE,
                    id_conflict_policy=WorkflowIDConflictPolicy.USE_EXISTING,
                    id_reuse_policy=WorkflowIDReusePolicy.ALLOW_DUPLICATE,
                )
        except (RPCError, TemporalUnavailable, TimeoutError) as err:
            message = f"kill-switch workflow {workflow_id} cannot start: {type(err).__name__}"
            raise KillSwitchNotStarted(message) from err
        return workflow_id

    async def is_running(self, halt_id: uuid.UUID) -> bool:
        """Whether this halt's kill-switch workflow is running (False when it never started)."""
        workflow_id = kill_switch_workflow_id(str(halt_id))
        try:
            async with asyncio.timeout(self._timeout.total_seconds()):
                handle = (await self._connected()).get_workflow_handle(workflow_id)
                description = await handle.describe()
        except RPCError as err:
            if err.status is RPCStatusCode.NOT_FOUND:
                return False
            message = f"cannot ask about {workflow_id}: {type(err).__name__}"
            raise KillSwitchNotStarted(message) from err
        except (TemporalUnavailable, TimeoutError) as err:
            message = f"cannot ask about {workflow_id}: {type(err).__name__}"
            raise KillSwitchNotStarted(message) from err
        return description.status == WorkflowExecutionStatus.RUNNING

    async def _connected(self) -> Client:
        if self._client is None:
            self._client = await self._factory()
        return self._client
