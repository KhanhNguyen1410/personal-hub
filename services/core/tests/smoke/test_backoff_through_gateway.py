"""Backoff keyed on the real client address, even when the client lies in X-Forwarded-For."""

import asyncio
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
LOGIN = "/api/core/v1/auth/login"
BAD = {"username": "nobody", "password": "wrong"}
BLOCK_SECONDS = 2.0


@pytest.fixture
async def gateway() -> AsyncIterator[httpx.AsyncClient]:
    async with httpx.AsyncClient(base_url=HUB_ORIGIN, verify=trusted(), timeout=5.0) as client:
        yield client


async def test_spoofed_forwarded_for_does_not_escape_backoff(gateway: httpx.AsyncClient) -> None:
    statuses = []
    for i in range(4):
        response = await gateway.post(
            LOGIN,
            json=BAD,
            headers={"Origin": HUB_ORIGIN, "X-Forwarded-For": f"203.0.113.{i}"},
        )
        statuses.append((response.status_code, response.headers.get("content-type")))

    # 429 with problem+json comes from core (login-backoff), not from Traefik's rate limit.
    assert statuses[-1] == (429, "application/problem+json")
    await asyncio.sleep(BLOCK_SECONDS)  # let the block end so later tests can log in
    good = {
        "username": os.environ.get("HUB_DEV_USERNAME", "khanh"),
        "password": os.environ.get("HUB_DEV_PASSWORD", "dev-password-change-me"),
    }
    cleared = await gateway.post(LOGIN, json=good, headers={"Origin": HUB_ORIGIN})
    assert cleared.status_code == 200
