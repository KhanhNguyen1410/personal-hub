"""`trading` behind Traefik, with a token that the real `core` signed."""

import asyncio
import os
import ssl
import time
from collections.abc import AsyncIterator
from pathlib import Path

import httpx
import pytest

pytestmark = pytest.mark.smoke

CERT = Path("var/certs/localhost.crt")
HUB_ORIGIN = f"https://localhost:{os.environ.get('HUB_GATEWAY_HTTPS_PORT', '8443')}"
REQUEST_TIMEOUT_SECONDS = 5.0
# Core caches each manifest for 15 s, so a service that just came up may need that long to show.
REGISTRY_WAIT_SECONDS = 20
POLL_SECONDS = 1


def trusted() -> ssl.SSLContext:
    # WATCH: không tạo ở mức module: `make check` thu thập cả test smoke khi chưa có cert (CI).
    return ssl.create_default_context(cafile=CERT)


@pytest.fixture
async def gateway() -> AsyncIterator[httpx.AsyncClient]:
    async with httpx.AsyncClient(
        base_url=HUB_ORIGIN, verify=trusted(), timeout=REQUEST_TIMEOUT_SECONDS
    ) as client:
        yield client


async def bearer(gateway: httpx.AsyncClient) -> dict[str, str]:
    login = await gateway.post(
        "/api/core/v1/auth/login",
        json={
            "username": os.environ.get("HUB_DEV_USERNAME", "khanh"),
            "password": os.environ.get("HUB_DEV_PASSWORD", "dev-password-change-me"),
        },
        headers={"Origin": HUB_ORIGIN},
    )
    return {"Authorization": f"Bearer {login.json()['access_token']}"}


async def test_trading_requires_token(gateway: httpx.AsyncClient) -> None:
    response = await gateway.get("/api/trading/v1/account")

    assert response.status_code == 401


async def test_trading_health_through_gateway(gateway: httpx.AsyncClient) -> None:
    headers = await bearer(gateway)

    account = await gateway.get("/api/trading/v1/account", headers=headers)
    trades = await gateway.get("/api/trading/v1/trades", headers=headers)

    assert account.status_code == 200
    assert account.json()["environment"] == "paper"
    # WATCH: không đòi `False`: kill switch là trạng thái do người vận hành đặt (và e2e để nó
    # bật); test này chỉ kiểm API đọc được trạng thái đó.
    assert isinstance(account.json()["risk"]["halted"], bool)
    assert trades.status_code == 200
    assert trades.json()["items"] is not None


async def test_registry_lists_trading_as_available(gateway: httpx.AsyncClient) -> None:
    headers = await bearer(gateway)
    deadline = time.monotonic() + REGISTRY_WAIT_SECONDS
    trading: dict[str, object] = {}
    while time.monotonic() < deadline:
        services = (await gateway.get("/api/core/v1/registry", headers=headers)).json()["services"]
        trading = next((s for s in services if s["name"] == "trading"), {})
        if trading.get("status") == "available":
            break
        await asyncio.sleep(POLL_SECONDS)

    assert trading["status"] == "available"
    assert [m["path"] for m in trading["menu"]] == [  # type: ignore[attr-defined]
        "/hub/trading/chart",
        "/hub/trading/journal",
        "/hub/trading/account",
    ]
