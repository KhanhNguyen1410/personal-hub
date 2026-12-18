"""The registry through Traefik, with a real login."""

import os
import ssl
from collections.abc import AsyncIterator
from pathlib import Path

import httpx
import pytest

pytestmark = pytest.mark.smoke

CERT = Path("var/certs/localhost.crt")


def trusted() -> ssl.SSLContext:
    # WATCH: không tạo ở mức module: `make check` thu thập cả test smoke khi chưa có cert (CI).
    return ssl.create_default_context(cafile=CERT)


HUB_ORIGIN = f"https://localhost:{os.environ.get('HUB_GATEWAY_HTTPS_PORT', '8443')}"


@pytest.fixture
async def gateway() -> AsyncIterator[httpx.AsyncClient]:
    async with httpx.AsyncClient(base_url=HUB_ORIGIN, verify=trusted(), timeout=5.0) as client:
        yield client


async def test_registry_lists_core_as_available(gateway: httpx.AsyncClient) -> None:
    login = await gateway.post(
        "/api/core/v1/auth/login",
        json={
            "username": os.environ.get("HUB_DEV_USERNAME", "khanh"),
            "password": os.environ.get("HUB_DEV_PASSWORD", "dev-password-change-me"),
        },
        headers={"Origin": HUB_ORIGIN},
    )
    bearer = {"Authorization": f"Bearer {login.json()['access_token']}"}

    response = await gateway.get("/api/core/v1/registry", headers=bearer)

    assert response.status_code == 200
    core = next(s for s in response.json()["services"] if s["name"] == "core")
    assert core["status"] == "available"
    assert core["menu"][0]["path"] == "/hub/core"
