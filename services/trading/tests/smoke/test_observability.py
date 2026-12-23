"""P5 acceptance: make `trading-worker` fail and follow the alert to its log and trace.

Run by `make obs-smoke` on the stack of `make obs-up` (Compose project `personal-hub-obs`), where
the exchange and the Telegram Bot API are fakes. `make obs-smoke via=telegram` sends the alerts
through the real alert bot instead; the text of a message can then only be read by a person, so
these tests check Alertmanager's alert and its delivery counters.

WATCH: these tests engage and release the kill switch and kill containers. They refuse to run
against any other Compose project.
"""

import json
import os
import ssl
import uuid
from collections.abc import AsyncIterator

import httpx
import pytest
from history_secrets import leaks
from obs_smoke import (
    AlertQuery,
    ObsStack,
    link_of,
    spans_of,
    without_ids,
    without_vendor_constants,
)
from testnet_stack import CERT, HUB_ORIGIN, REQUEST_TIMEOUT_SECONDS, TRADING, Hub, until

from hub_tools import obs_stack

pytestmark = pytest.mark.smoke

WORKER = "trading-worker"
ALERT_SECONDS = 120  # five tries of the activity, the rule every 15 s, group_wait 10 s
TARGET_DOWN_SECONDS = 150
RESOLVED_SECONDS = 180  # group_interval 1m and a scrape
STORED_SECONDS = 60
MIN_LOG_LINES = 100


@pytest.fixture
def via() -> str:
    channel = os.environ.get("TRADING_OBS_VIA", "hub")
    assert channel in {"hub", "telegram"}, f"via must be hub or telegram, not {channel}"
    return channel


@pytest.fixture
async def monitoring(via: str) -> AsyncIterator[ObsStack]:
    async with httpx.AsyncClient(timeout=REQUEST_TIMEOUT_SECONDS) as http:
        stack = ObsStack(http, via)
        stack.require_smoke_project()
        yield stack


@pytest.fixture
async def gateway() -> AsyncIterator[httpx.AsyncClient]:
    async with httpx.AsyncClient(
        base_url=HUB_ORIGIN,
        verify=ssl.create_default_context(cafile=CERT),
        timeout=REQUEST_TIMEOUT_SECONDS,
    ) as client:
        yield client


@pytest.fixture
async def stack(
    monitoring: ObsStack, gateway: httpx.AsyncClient, monkeypatch: pytest.MonkeyPatch
) -> ObsStack:
    """A clean start: fake exchange answering, worker synced, kill switch off, no old alerts."""
    monkeypatch.setenv("HUB_DEV_USERNAME", "obs-smoke")
    monkeypatch.setenv("HUB_DEV_PASSWORD", "obs-smoke-password")
    await monitoring.set_exchange("ok")
    # WATCH: Alertmanager giữ nhóm cảnh báo trong RAM và gửi tin tiếp theo của một nhóm lỗi sau 30
    # phút. Không tạo lại thì lần chạy thứ hai không nhận được tin nào trong 120 giây.
    await monitoring.docker("up", "-d", "--no-deps", "--force-recreate", "--wait", "alertmanager")
    await monitoring.docker("restart", WORKER)
    await monitoring.worker_up()
    hub = await Hub.login(gateway)
    if await hub.halted():
        # WATCH: còn workflow cũ thì lần kill sau chỉ nhập vào nó (USE_EXISTING) và `request_id`
        # mới không tới worker. Release tự động chỉ hợp lệ trên stack giả (đã kiểm ở trên).
        await monitoring.no_kill_switch_running()
        await hub.release()
    return monitoring


async def test_failing_worker_alerts_with_a_link_to_its_logs_and_trace(
    stack: ObsStack, gateway: httpx.AsyncClient, via: str
) -> None:
    hub = await Hub.login(gateway)
    seen = len(await stack.messages())
    await stack.set_exchange("fail")
    request_id = str(uuid.uuid4())

    response = await gateway.post(
        f"{TRADING}/kill-switch", headers={**hub.headers, "X-Request-Id": request_id}
    )

    assert response.status_code == 202, response.text
    assert response.headers["X-Request-Id"] == request_id
    link = await alerted_link(stack, request_id, after=seen, via=via)
    assert link["var-request_id"] == request_id
    await assert_logs(stack, link["var-request_id"])
    await assert_trace(stack, link["var-trace_id"])
    assert await stack.order_create_calls() == 0


async def alerted_link(stack: ObsStack, request_id: str, *, after: int, via: str) -> dict[str, str]:
    """The variables of the link the alert carries: from the message, or from Alertmanager."""

    async def alert() -> dict[str, str] | None:
        for found in await stack.alerts():
            if found["labels"].get("request_id") == request_id:
                return dict(found["labels"])
        return None

    labels = await until(alert, within=ALERT_SECONDS, what=f"an alert of {request_id}")
    await stack.sent_to_telegram(within=ALERT_SECONDS)
    if via == "telegram":
        return {"var-request_id": labels["request_id"], "var-trace_id": labels["trace_id"]}
    message = await stack.message(request_id, "hub-request", after=after, within=ALERT_SECONDS)
    return link_of(message, request_id)


async def assert_logs(stack: ObsStack, request_id: str) -> None:
    async def both_services() -> list[tuple[str, str]] | None:
        lines = await stack.log_lines(f'{{service_name=~".+"}} |= "{request_id}"')
        services = {service for service, _ in lines}
        return lines if {"trading", WORKER} <= services else None

    lines = await until(
        both_services, within=STORED_SECONDS, what=f"log lines of {request_id} in both services"
    )
    failed = [json.loads(line) for service, line in lines if service == WORKER]
    assert any(
        entry.get("event") == "activity_failed" and entry.get("activity") == "kill_cancel_all"
        for entry in failed
    )


async def assert_trace(stack: ObsStack, trace_id: str) -> None:
    async def whole_trace() -> list[tuple[str, str, bool]] | None:
        spans = spans_of(await stack.trace(trace_id))
        services = {service for service, _, _ in spans}
        return spans if {"gateway", "trading", WORKER} <= services else None

    spans = await until(whole_trace, within=STORED_SECONDS, what=f"trace {trace_id}")
    assert (WORKER, "RunActivity:kill_cancel_all", True) in spans


async def test_killed_worker_raises_target_down_and_resolves(stack: ObsStack, via: str) -> None:
    down = AlertQuery(name="TargetDown", service=WORKER)
    seen = len(await stack.messages())

    await stack.docker("kill", WORKER)

    await stack.alert(down, within=TARGET_DOWN_SECONDS)
    await stack.sent_to_telegram(within=ALERT_SECONDS)
    if via == "hub":
        await stack.message("TargetDown", WORKER, after=seen, within=ALERT_SECONDS)

    await stack.docker("start", WORKER)

    async def gone() -> bool | None:
        names = [
            (a["labels"]["alertname"], a["labels"].get("service")) for a in await stack.alerts()
        ]
        return None if (down.name, down.service) in names else True

    await until(gone, within=RESOLVED_SECONDS, what="TargetDown to end")
    if via == "hub":
        await stack.message("Đã hết", "TargetDown", after=seen, within=RESOLVED_SECONDS)


async def test_crash_at_startup_is_reported(stack: ObsStack, via: str) -> None:
    seen = len(await stack.messages())
    await stack.set_exchange("fail")

    await stack.docker("restart", WORKER)

    crash = AlertQuery(name="ErrorWithoutRequestId", service=WORKER)
    alert = await stack.alert(crash, within=ALERT_SECONDS)
    assert alert["labels"]["event"] == "process_crashed"
    await stack.sent_to_telegram(within=ALERT_SECONDS)
    if via == "hub":
        await stack.message("process_crashed", WORKER, after=seen, within=ALERT_SECONDS)
    await stack.set_exchange("ok")


async def test_stored_logs_and_traces_hold_no_secret(monitoring: ObsStack) -> None:
    lines = [line for _, line in await monitoring.log_lines('{service_name=~".+"}')]
    trace_ids = await monitoring.trace_ids()
    traces = [await monitoring.trace(trace_id) for trace_id in trace_ids]

    # Guards the scan itself: an empty store would also "hold no secret".
    assert len(lines) > MIN_LOG_LINES
    assert traces
    stored = "\n".join([*lines, *map(json.dumps, traces)])
    fakes = [name for name, value in obs_stack.FAKE_SECRETS.items() if value in stored]
    assert [name for name in fakes if name != "alertmanager_chat_id"] == []
    assert leaks(json.dumps([without_vendor_constants(line) for line in lines])) == []
    for trace in traces:
        assert leaks(json.dumps(without_ids(trace))) == []
