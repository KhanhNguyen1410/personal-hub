"""Fake activities, under their real names, for the tests of the recovery workflows."""

import asyncio
from collections import Counter
from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import timedelta
from typing import Any, Literal

from temporalio import activity

from hub_common.temporal.approval import (
    ApprovalState,
    CreateApprovalRequest,
    NotificationRequest,
)
from hub_common.temporal.retry import PermanentActivityError
from ops.adapters.temporal.activities import (
    DownService,
    IncidentUpdate,
    OpenIncidentRequest,
    PlaybookAnswer,
    PlaybookOrder,
)

APPROVAL_ID = "8c4f2a5e-9d7b-4c3a-a1e0-f6b2d3c4e5f6"
LONGER_THAN_ANY_TIMEOUT = 3600

# `lost-*`: the host did get the request, then the answer never came back.
type Reply = Literal["restarted", "refused", "busy", "failed", "lost-error", "lost-timeout"]
type Decision = Literal["approved", "rejected", "pending", "refused-by-core"]


@dataclass
class RecoveryWorld:
    """One dead `learning-worker`, a person who answers `decision`, a host that gives `replies`."""

    decision: Decision = "approved"
    replies: list[Reply] = field(default_factory=lambda: ["restarted"])
    down: bool = True
    # The service comes back by itself once it was looked at this many times.
    back_after_looks: int | None = None
    # What the host really did, whatever it answered.
    restart_works: bool = True
    calls: Counter[str] = field(default_factory=Counter)
    approvals: list[CreateApprovalRequest] = field(default_factory=list)
    incidents: list[OpenIncidentRequest] = field(default_factory=list)
    updates: list[IncidentUpdate] = field(default_factory=list)
    orders: list[PlaybookOrder] = field(default_factory=list)
    sent: list[NotificationRequest] = field(default_factory=list)
    asked: asyncio.Event = field(default_factory=asyncio.Event)
    hanging: asyncio.Event = field(default_factory=asyncio.Event)

    def statuses(self) -> list[tuple[str, bool]]:
        return [(update.status.value, update.closed) for update in self.updates]

    def activities(self) -> list[Callable[..., Any]]:
        return [*self._core(), *self._ops()]

    def _core(self) -> list[Callable[..., Any]]:
        @activity.defn(name="create_approval")
        async def create_approval(request: CreateApprovalRequest) -> ApprovalState:
            if self.decision == "refused-by-core":
                message = "403"
                raise PermanentActivityError(message)
            self.approvals.append(request)
            self.asked.set()
            deadline = activity.info().current_attempt_scheduled_time + timedelta(
                seconds=request.ttl_seconds
            )
            return ApprovalState(
                id=APPROVAL_ID, status=self.decision, expires_at=deadline.isoformat()
            )

        @activity.defn(name="expire_approval")
        async def expire_approval(approval_id: str) -> ApprovalState:
            return ApprovalState(id=approval_id, status="expired", expires_at="")

        @activity.defn(name="send_notification")
        async def send_notification(request: NotificationRequest) -> None:
            self.sent.append(request)

        return [create_approval, expire_approval, send_notification]

    def _ops(self) -> list[Callable[..., Any]]:
        @activity.defn(name="check_components")
        async def check_components() -> list[DownService]:
            return [
                DownService(
                    service="learning-worker",
                    problem="no poller",
                    since="2026-12-30T07:00:00+00:00",
                )
            ]

        @activity.defn(name="open_incident")
        async def open_incident(request: OpenIncidentRequest) -> None:
            self.incidents.append(request)

        @activity.defn(name="record_incident")
        async def record_incident(update: IncidentUpdate) -> None:
            self.updates.append(update)

        @activity.defn(name="is_down")
        async def is_down(_: str) -> bool:
            self.calls["is_down"] += 1
            if self.back_after_looks is not None and self.calls["is_down"] > self.back_after_looks:
                self.down = False
            return self.down

        @activity.defn(name="run_playbook")
        async def run_playbook(order: PlaybookOrder) -> PlaybookAnswer:
            self.orders.append(order)
            return await self._reply()

        return [check_components, open_incident, record_incident, is_down, run_playbook]

    async def _reply(self) -> PlaybookAnswer:
        reply = self.replies.pop(0)
        if reply in ("busy", "refused"):
            return PlaybookAnswer(status=reply, reason="deploy-running")
        self.down = not self.restart_works
        if reply == "lost-error":
            message = "the connection was cut"
            raise RuntimeError(message)
        if reply == "lost-timeout":
            self.hanging.set()
            await asyncio.sleep(LONGER_THAN_ANY_TIMEOUT)  # cancelled when its worker stops
        return PlaybookAnswer(status=reply, reason="")
