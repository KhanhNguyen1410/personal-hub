"""`ApprovalSignaler` on Temporal: wake the waiting workflow after a decision is committed."""

import asyncio
import uuid
from collections.abc import Awaitable, Callable, Sequence
from typing import Final

import structlog
from temporalio.client import Client
from temporalio.service import RPCError, RPCStatusCode

from hub_common.temporal import TemporalSettings, TemporalUnavailable, connect

log = structlog.get_logger()

SIGNAL: Final = "approval_decided"
DEFAULT_DELAYS: Final = (0.2, 0.4)  # three attempts in all
DEFAULT_TIMEOUT_SECONDS: Final = 3.0

# The workflow is gone or the request is wrong: asking again cannot help.
FINAL_STATUSES: Final = frozenset({RPCStatusCode.NOT_FOUND, RPCStatusCode.INVALID_ARGUMENT})

Connect = Callable[[TemporalSettings], Awaitable[Client]]


class TemporalApprovalSignaler:
    """Connects on first use, so `core` starts and serves logins while Temporal is down (G2)."""

    def __init__(
        self,
        settings: TemporalSettings,
        *,
        connect: Connect = connect,
        delays: Sequence[float] = DEFAULT_DELAYS,
        timeout_seconds: float = DEFAULT_TIMEOUT_SECONDS,
    ) -> None:
        self._settings = settings
        self._connect = connect
        self._delays = tuple(delays)
        self._timeout = timeout_seconds
        self._client: Client | None = None
        self._lock = asyncio.Lock()
        # Wake-ups given up on since start; no metrics endpoint yet (P5), the log has each one.
        self.failures = 0

    async def wake(self, workflow_id: str, approval_id: uuid.UUID) -> None:
        last_error = ""
        for attempt, delay in enumerate((*self._delays, None), start=1):
            try:
                # WATCH: timeout bọc cả connect lẫn signal: request quyết định đang chờ ở đây.
                async with asyncio.timeout(self._timeout):
                    client = await self._client_or_connect()
                    await client.get_workflow_handle(workflow_id).signal(SIGNAL, str(approval_id))
            except (TemporalUnavailable, RPCError, RuntimeError, TimeoutError) as err:
                last_error = f"{type(err).__name__}: {err}"
                if isinstance(err, RPCError) and err.status in FINAL_STATUSES:
                    break
                self._client = None  # reconnect next time; the channel may be dead
                log.info("approval_signal_retry", attempt=attempt, error=last_error)
                if delay is not None:
                    await asyncio.sleep(delay)
                continue
            return
        self.failures += 1
        # LEARN: không ném: quyết định đã commit; workflow sẽ đọc DB khi tới hạn (ADR-012).
        log.error(
            "approval_signal_failed",
            workflow_id=workflow_id,
            approval_id=str(approval_id),
            error=last_error,
            failures=self.failures,
        )

    async def _client_or_connect(self) -> Client:
        async with self._lock:
            if self._client is None:
                self._client = await self._connect(self._settings)
            return self._client
