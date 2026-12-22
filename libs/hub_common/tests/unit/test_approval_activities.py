"""`ApprovalActivities`: core's answers become states, permanent or retryable failures."""

import json
from collections.abc import AsyncGenerator

import httpx
import pytest

from hub_common.auth import ServiceTokenRejected, ServiceTokenUnavailable
from hub_common.temporal.approval import (
    ApprovalActivities,
    ApprovalState,
    CoreCallFailed,
    CreateApprovalRequest,
    NotificationRequest,
)
from hub_common.temporal.retry import PermanentActivityError

APPROVAL_ID = "8c4f2a5e-9d7b-4c3a-a1e0-f6b2d3c4e5f6"
EXPIRES = "2026-12-22T02:00:00Z"
REQUEST = CreateApprovalRequest(
    kind="k",
    title="t",
    details={"n": "1"},
    workflow_id="wf",
    idempotency_key="key",
    ttl_seconds=60,
)


def activities(status: int, seen: list[httpx.Request] | None = None) -> ApprovalActivities:
    def handle(request: httpx.Request) -> httpx.Response:
        if seen is not None:
            seen.append(request)
        body = {"id": APPROVAL_ID, "status": "pending", "expires_at": EXPIRES}
        return httpx.Response(status, json=body)

    return ApprovalActivities(
        httpx.AsyncClient(transport=httpx.MockTransport(handle), base_url="http://core")
    )


async def test_create_posts_the_request_and_returns_the_state() -> None:
    seen: list[httpx.Request] = []

    state = await activities(201, seen).create_approval(REQUEST)

    assert state == ApprovalState(id=APPROVAL_ID, status="pending", expires_at=EXPIRES)
    assert (seen[0].method, seen[0].url.path) == ("POST", "/v1/approvals")
    assert json.loads(seen[0].content)["idempotency_key"] == "key"


async def test_read_and_expire_hit_their_paths() -> None:
    seen: list[httpx.Request] = []
    api = activities(200, seen)

    await api.read_approval(APPROVAL_ID)
    await api.expire_approval(APPROVAL_ID)

    assert [(r.method, r.url.path) for r in seen] == [
        ("GET", f"/v1/approvals/{APPROVAL_ID}"),
        ("POST", f"/v1/approvals/{APPROVAL_ID}/expire"),
    ]


async def test_notification_is_posted() -> None:
    seen: list[httpx.Request] = []

    await activities(202, seen).send_notification(NotificationRequest(event="e", title="t"))

    assert json.loads(seen[0].content) == {
        "event": "e",
        "severity": "info",
        "title": "t",
        "body": "",
    }


@pytest.mark.parametrize("status", [400, 403, 404, 422])
async def test_client_errors_are_permanent(status: int) -> None:
    with pytest.raises(PermanentActivityError):
        await activities(status).read_approval(APPROVAL_ID)


async def test_server_errors_are_retryable() -> None:
    with pytest.raises(CoreCallFailed):
        await activities(503).read_approval(APPROVAL_ID)


async def test_transport_errors_are_retryable() -> None:
    def refuse(request: httpx.Request) -> httpx.Response:
        raise httpx.ConnectError("refused", request=request)

    http = httpx.AsyncClient(transport=httpx.MockTransport(refuse), base_url="http://core")

    with pytest.raises(CoreCallFailed):
        await ApprovalActivities(http).read_approval(APPROVAL_ID)


def failing_auth(error: Exception) -> httpx.Auth:
    class Refuse(httpx.Auth):
        async def async_auth_flow(
            self, request: httpx.Request
        ) -> AsyncGenerator[httpx.Request, httpx.Response]:
            raise error
            yield request  # pragma: no cover - makes this a generator

    return Refuse()


async def test_rejected_service_credentials_are_permanent() -> None:
    # A wrong secret or a disabled client: retrying only floods core with denied-token alerts.
    http = httpx.AsyncClient(
        transport=httpx.MockTransport(lambda _: httpx.Response(200)),
        base_url="http://core",
        auth=failing_auth(ServiceTokenRejected("invalid_client")),
    )

    with pytest.raises(PermanentActivityError):
        await ApprovalActivities(http).read_approval(APPROVAL_ID)


async def test_unreachable_token_endpoint_is_retryable() -> None:
    http = httpx.AsyncClient(
        transport=httpx.MockTransport(lambda _: httpx.Response(200)),
        base_url="http://core",
        auth=failing_auth(ServiceTokenUnavailable("core down")),
    )

    with pytest.raises(CoreCallFailed):
        await ApprovalActivities(http).read_approval(APPROVAL_ID)
