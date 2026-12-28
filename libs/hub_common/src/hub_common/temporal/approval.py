"""A human approval step for workflows (spec §4.4, ADR-012).

`request_approval` and `ask_approval` run inside a workflow. The truth is the row in
`core.approvals`: the `approval_decided` signal only wakes the workflow, which then reads the row.
A lost signal costs nothing but time: at the deadline the workflow calls `expire`, which returns the
decision that won if there was one. `ApprovalActivities` are the HTTP calls to core, with a service
token.
"""

import uuid
from collections.abc import Mapping
from dataclasses import dataclass, field
from datetime import datetime, timedelta
from enum import StrEnum
from typing import Final

import httpx
from temporalio import activity, workflow

from hub_common.auth.errors import ServiceTokenRejected, ServiceTokenUnavailable
from hub_common.temporal.retry import OUTAGE_BUDGET, OUTAGE_TOLERANT, PermanentActivityError

SIGNAL: Final = "approval_decided"
# One HTTP call to core, retries excluded (HTTP_CALL spaces those out).
CALL_TIMEOUT: Final = timedelta(seconds=15)
_CLIENT_ERRORS: Final = range(400, 500)
_DETAIL: Final = 200  # characters of core's problem body kept in the error


class ApprovalOutcome(StrEnum):
    APPROVED = "approved"
    REJECTED = "rejected"
    EXPIRED = "expired"


@dataclass(frozen=True, slots=True, kw_only=True)
class ApprovalSpec:
    kind: str
    title: str
    details: dict[str, str]
    ttl: timedelta


@dataclass(frozen=True, slots=True, kw_only=True)
class ApprovalResult:
    """The final decision and which row of `core.approvals` holds it."""

    id: str
    outcome: ApprovalOutcome


@dataclass(frozen=True, slots=True, kw_only=True)
class CreateApprovalRequest:
    kind: str
    title: str
    details: dict[str, str]
    workflow_id: str
    idempotency_key: str
    ttl_seconds: int


@dataclass(frozen=True, slots=True, kw_only=True)
class ApprovalState:
    """What a workflow needs of core's `Approval`. Strings: they cross the data converter."""

    id: str
    status: str
    expires_at: str  # ISO 8601 with offset, from core's clock


@dataclass(frozen=True, slots=True, kw_only=True)
class NotificationRequest:
    event: str
    title: str
    body: str = ""
    severity: str = "info"


def _outcome(status: str) -> ApprovalOutcome | None:
    """None while pending."""
    return None if status == "pending" else ApprovalOutcome(status)


@dataclass(slots=True)
class _Wakeup:
    approval_id: uuid.UUID | None = None
    woken: bool = field(default=False)

    def on_signal(self, approval_id: str) -> None:
        # WATCH: handler ném lỗi thì workflow task fail ở MỌI lần replay (signal nằm trong history):
        # workflow kẹt vĩnh viễn. Payload lạ chỉ log rồi bỏ qua.
        try:
            signalled = uuid.UUID(approval_id)
        except ValueError, TypeError, AttributeError:
            workflow.logger.warning("approval_decided signal ignored: %r", approval_id)
            return
        # Before the id is known (signal raced the activity result), any wake-up is accepted:
        # the worst case is one extra read.
        if self.approval_id is None or signalled == self.approval_id:
            self.woken = True

    def is_woken(self) -> bool:
        return self.woken


async def request_approval(spec: ApprovalSpec) -> ApprovalOutcome:
    """`ask_approval`, for callers that need only the decision."""
    return (await ask_approval(spec)).outcome


async def ask_approval(spec: ApprovalSpec) -> ApprovalResult:
    """Ask a human; return what the database says once it is final. Call only in a workflow."""
    info = workflow.info()
    wakeup = _Wakeup()
    workflow.set_signal_handler(SIGNAL, wakeup.on_signal)
    # LEARN: workflow.uuid4() xác định (deterministic): replay ra cùng giá trị, nên retry của
    # activity và replay đều gửi cùng idempotency key.
    request = CreateApprovalRequest(
        kind=spec.kind,
        title=spec.title,
        details=spec.details,
        workflow_id=info.workflow_id,
        idempotency_key=f"{info.workflow_id}:{info.run_id}:{spec.kind}:{workflow.uuid4()}",
        ttl_seconds=int(spec.ttl.total_seconds()),
    )
    state = await workflow.execute_activity_method(
        ApprovalActivities.create_approval,
        request,
        start_to_close_timeout=CALL_TIMEOUT,
        schedule_to_close_timeout=OUTAGE_BUDGET,
        retry_policy=OUTAGE_TOLERANT,
    )
    wakeup.approval_id = uuid.UUID(state.id)
    while (outcome := _outcome(state.status)) is None:
        state = await _next_state(wakeup, state)
    return ApprovalResult(id=state.id, outcome=outcome)


async def _next_state(wakeup: _Wakeup, state: ApprovalState) -> ApprovalState:
    """Wait for a wake-up or the deadline, then ask core again."""
    remaining = datetime.fromisoformat(state.expires_at) - workflow.now()
    if remaining > timedelta(0):
        try:
            await workflow.wait_condition(wakeup.is_woken, timeout=remaining)
        except TimeoutError:
            pass  # the deadline: expire below
        else:
            wakeup.woken = False
            # WATCH: "pending" ở đây không phải lỗi: vòng lặp chờ tiếp tới signal sau hoặc tới hạn.
            return await workflow.execute_activity_method(
                ApprovalActivities.read_approval,
                state.id,
                start_to_close_timeout=CALL_TIMEOUT,
                schedule_to_close_timeout=OUTAGE_BUDGET,
                retry_policy=OUTAGE_TOLERANT,
            )
    # Expire returns the final row: the decision, when one won the race.
    return await workflow.execute_activity_method(
        ApprovalActivities.expire_approval,
        state.id,
        start_to_close_timeout=CALL_TIMEOUT,
        schedule_to_close_timeout=OUTAGE_BUDGET,
        retry_policy=OUTAGE_TOLERANT,
    )


class CoreCallFailed(Exception):  # noqa: N818 - reads as what happened, like TemporalUnavailable
    """core did not answer, or answered 5xx: worth retrying."""


class ApprovalActivities:
    """HTTP calls to core. `http` has `base_url` = core and `ServiceTokenAuth` attached."""

    def __init__(self, http: httpx.AsyncClient) -> None:
        self._http = http

    @activity.defn(name="create_approval")
    async def create_approval(self, request: CreateApprovalRequest) -> ApprovalState:
        body = {
            "kind": request.kind,
            "title": request.title,
            "details": request.details,
            "workflow_id": request.workflow_id,
            "idempotency_key": request.idempotency_key,
            "ttl_seconds": request.ttl_seconds,
        }
        return _state(await self._call("POST", "/v1/approvals", json=body))

    @activity.defn(name="read_approval")
    async def read_approval(self, approval_id: str) -> ApprovalState:
        return _state(await self._call("GET", f"/v1/approvals/{approval_id}"))

    @activity.defn(name="expire_approval")
    async def expire_approval(self, approval_id: str) -> ApprovalState:
        return _state(await self._call("POST", f"/v1/approvals/{approval_id}/expire"))

    @activity.defn(name="send_notification")
    async def send_notification(self, request: NotificationRequest) -> None:
        body = {
            "event": request.event,
            "severity": request.severity,
            "title": request.title,
            "body": request.body,
        }
        await self._call("POST", "/v1/notifications", json=body)

    async def _call(
        self, method: str, path: str, *, json: Mapping[str, object] | None = None
    ) -> httpx.Response:
        try:
            response = await self._http.request(method, path, json=json)
        # WATCH: lỗi lấy service token xảy ra BÊN TRONG `request` (httpx.Auth) và không phải
        # httpx.HTTPError: phải phân loại riêng, nếu không secret sai bị thử lại 5 lần mỗi activity.
        except ServiceTokenRejected as err:
            message = f"{method} {path}: core refused this service's credentials"
            raise PermanentActivityError(message) from err
        except (httpx.HTTPError, ServiceTokenUnavailable) as err:
            message = f"{method} {path}: {type(err).__name__}"
            raise CoreCallFailed(message) from err
        if response.status_code in _CLIENT_ERRORS:
            # Retrying the same request cannot turn a 4xx into a success.
            message = f"{method} {path}: {response.status_code} {response.text[:_DETAIL]}"
            raise PermanentActivityError(message)
        if response.is_error:
            message = f"{method} {path}: {response.status_code}"
            raise CoreCallFailed(message)
        return response


def _state(response: httpx.Response) -> ApprovalState:
    body = response.json()
    return ApprovalState(id=body["id"], status=body["status"], expires_at=body["expires_at"])
