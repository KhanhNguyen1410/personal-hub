"""The seeded dev user logs in through Traefik, the way the SPA will."""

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
REQUEST_TIMEOUT_SECONDS = 5.0
ACCESS_TOKEN_SECONDS = 900


@pytest.fixture
async def gateway() -> AsyncIterator[httpx.AsyncClient]:
    async with httpx.AsyncClient(
        base_url=HUB_ORIGIN, verify=trusted(), timeout=REQUEST_TIMEOUT_SECONDS
    ) as client:
        yield client


async def test_dev_user_logs_in_through_gateway(gateway: httpx.AsyncClient) -> None:
    # `make seed-dev-user` created this user from the same variables in `.env`.
    response = await gateway.post(
        "/api/core/v1/auth/login",
        json={
            "username": os.environ.get("HUB_DEV_USERNAME", "khanh"),
            "password": os.environ.get("HUB_DEV_PASSWORD", "dev-password-change-me"),
        },
        headers={"Origin": HUB_ORIGIN},
    )

    assert response.status_code == 200
    assert response.json()["expires_in"] == ACCESS_TOKEN_SECONDS
    cookie = response.headers["set-cookie"]
    assert "hub_refresh=" in cookie
    assert "Path=/api/core/v1/auth" in cookie

    me = await gateway.get(
        "/api/core/v1/me",
        headers={"Authorization": f"Bearer {response.json()['access_token']}"},
    )
    assert me.status_code == 200
