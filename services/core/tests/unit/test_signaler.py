"""`TemporalApprovalSignaler`: lazy connect, bounded retries, never raises."""

import asyncio
import uuid
from typing import cast

from prometheus_client import REGISTRY
from temporalio.client import Client
from temporalio.service import RPCError, RPCStatusCode

from core.adapters.temporal.signals import SIGNAL, TemporalApprovalSignaler
from hub_common.temporal import TemporalSettings, TemporalUnavailable

SETTINGS = TemporalSettings(address="temporal:7233")
APPROVAL = uuid.UUID(int=5)


class FakeHandle:
    def __init__(self, client: FakeClient, workflow_id: str) -> None:
        self._client, self._workflow_id = client, workflow_id

    async def signal(self, name: str, arg: str) -> None:
        self._client.calls += 1
        if self._client.error is not None:
            raise self._client.error
        if self._client.calls <= self._client.fail_first:
            message = "frontend gone"  # what the Rust core raises on a dead channel
            raise RuntimeError(message)
        if self._client.hang:
            await asyncio.sleep(10)
        self._client.signals.append((self._workflow_id, name, arg))


class FakeClient:
    def __init__(
        self, *, fail_first: int = 0, hang: bool = False, error: Exception | None = None
    ) -> None:
        self.fail_first, self.hang, self.error = fail_first, hang, error
        self.calls = 0
        self.signals: list[tuple[str, str, str]] = []

    def get_workflow_handle(self, workflow_id: str) -> FakeHandle:
        return FakeHandle(self, workflow_id)


def signaler(client: FakeClient, connects: list[int] | None = None) -> TemporalApprovalSignaler:
    async def connect(_: TemporalSettings) -> Client:
        if connects is not None:
            connects.append(1)
        return cast(Client, client)

    return TemporalApprovalSignaler(SETTINGS, connect=connect, delays=(0, 0), timeout_seconds=0.05)


def failures() -> float:
    return REGISTRY.get_sample_value("hub_approval_signal_failures_total") or 0


async def test_wake_sends_the_approval_id_as_signal() -> None:
    client = FakeClient()

    await signaler(client).wake("learning.morning-plan", APPROVAL)

    assert client.signals == [("learning.morning-plan", SIGNAL, str(APPROVAL))]


async def test_client_is_connected_once_and_reused() -> None:
    connects: list[int] = []
    wake = signaler(FakeClient(), connects)

    await wake.wake("wf", APPROVAL)
    await wake.wake("wf", APPROVAL)

    assert len(connects) == 1


async def test_failure_is_retried_up_to_three_attempts() -> None:
    client = FakeClient(fail_first=2)

    await signaler(client).wake("wf", APPROVAL)

    assert client.calls == 3
    assert len(client.signals) == 1


async def test_gives_up_after_three_attempts_without_raising() -> None:
    before = failures()
    client = FakeClient(fail_first=5)
    wake = signaler(client)

    await wake.wake("wf", APPROVAL)

    assert client.calls == 3
    assert failures() == before + 1


async def test_hanging_signal_times_out_and_counts_as_failure() -> None:
    before = failures()
    wake = signaler(FakeClient(hang=True))

    await wake.wake("wf", APPROVAL)

    assert failures() == before + 1


async def test_temporal_down_does_not_raise() -> None:
    before = failures()

    async def refuse(_: TemporalSettings) -> Client:
        raise TemporalUnavailable("down")

    wake = TemporalApprovalSignaler(SETTINGS, connect=refuse, delays=(0, 0), timeout_seconds=0.05)

    await wake.wake("wf", APPROVAL)

    assert failures() == before + 1


async def test_unknown_workflow_is_not_retried() -> None:
    before = failures()
    client = FakeClient(error=RPCError("workflow not found", RPCStatusCode.NOT_FOUND, b""))
    wake = signaler(client)

    await wake.wake("gone", APPROVAL)

    assert client.calls == 1
    assert failures() == before + 1
