"""One-step workflows around the approval functions, and fake approval activities for tests."""

import asyncio
from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import timedelta
from typing import Any

from temporalio import activity, workflow

with workflow.unsafe.imports_passed_through():
    from hub_common.temporal.approval import (
        ApprovalOutcome,
        ApprovalResult,
        ApprovalSpec,
        ApprovalState,
        CreateApprovalRequest,
        ask_approval,
        request_approval,
    )

# As core sends it: `str(UUID)`, with hyphens.
APPROVAL_ID = "8c4f2a5e-9d7b-4c3a-a1e0-f6b2d3c4e5f6"
TTL = timedelta(hours=2)


def _spec() -> ApprovalSpec:
    return ApprovalSpec(kind="probe", title="Probe?", details={"n": "1"}, ttl=TTL)


@workflow.defn
class ApprovalProbeWorkflow:
    @workflow.run
    async def run(self) -> ApprovalOutcome:
        return await request_approval(_spec())


@workflow.defn
class ApprovalResultProbeWorkflow:
    @workflow.run
    async def run(self) -> ApprovalResult:
        return await ask_approval(_spec())


@dataclass
class FakeCore:
    """Approval activities registered under the real names; each read pops the next status."""

    reads: list[str] = field(default_factory=list)
    expire_status: str = "expired"
    expire_failures: int = 0
    created: list[CreateApprovalRequest] = field(default_factory=list)
    read_calls: int = 0
    expire_calls: int = 0
    is_created: asyncio.Event = field(default_factory=asyncio.Event)
    was_read: asyncio.Event = field(default_factory=asyncio.Event)
    expires_at: str = "2100-01-01T00:00:00+00:00"

    def _state(self, status: str) -> ApprovalState:
        return ApprovalState(id=APPROVAL_ID, status=status, expires_at=self.expires_at)

    def activities(self) -> list[Callable[..., Any]]:
        @activity.defn(name="create_approval")
        async def create_approval(request: CreateApprovalRequest) -> ApprovalState:
            self.created.append(request)
            # The fake core keeps the real deadline: now (workflow clock) plus the TTL.
            self.expires_at = (activity.info().current_attempt_scheduled_time + TTL).isoformat()
            self.is_created.set()
            return self._state("pending")

        @activity.defn(name="read_approval")
        async def read_approval(_: str) -> ApprovalState:
            self.read_calls += 1
            self.was_read.set()
            return self._state(self.reads.pop(0) if self.reads else "pending")

        @activity.defn(name="expire_approval")
        async def expire_approval(_: str) -> ApprovalState:
            self.expire_calls += 1
            if self.expire_calls <= self.expire_failures:
                message = "core is down"
                raise RuntimeError(message)
            return self._state(self.expire_status)

        return [create_approval, read_approval, expire_approval]
