"""The smoke stack (`make obs-up`) as `obs-smoke` and `paper-smoke` find it."""

import os
import ssl
from collections.abc import AsyncIterator

import httpx
import pytest
from hub_stack import CERT, HUB_ORIGIN, REQUEST_TIMEOUT_SECONDS, TRADING, Hub
from obs_smoke import ObsStack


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
    await monitoring.docker("restart", "trading-worker")
    await monitoring.worker_up()
    hub = await Hub.login(gateway)
    # A test that failed half-way may have left a trade waiting: the next one would be refused.
    await hub.reject_what_is_pending()
    account = await hub.get(f"{TRADING}/account")
    if account["positions"] and not account["risk"]["halted"]:
        await hub.kill()  # a test that failed half-way left a paper position
    if await hub.halted():
        # WATCH: còn workflow cũ thì lần kill sau chỉ nhập vào nó (USE_EXISTING) và `request_id`
        # mới không tới worker. Release tự động chỉ hợp lệ trên stack giả (đã kiểm ở trên).
        await monitoring.no_kill_switch_running()
        await hub.release()
        await monitoring.no_kill_switch_running()
    return monitoring
