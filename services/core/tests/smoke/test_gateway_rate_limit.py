"""Rate limit on auth paths. Kept apart because it drains the shared bucket."""

import asyncio
import os
import ssl
from pathlib import Path

import httpx
import pytest

pytestmark = pytest.mark.smoke

CERT = Path("var/certs/localhost.crt")


def trusted() -> ssl.SSLContext:
    # WATCH: không tạo ở mức module: `make check` thu thập cả test smoke khi chưa có cert (CI).
    return ssl.create_default_context(cafile=CERT)


HTTPS_PORT = os.environ.get("HUB_GATEWAY_HTTPS_PORT", "8443")
REQUESTS = 15
BUCKET_REFILL_SECONDS = 25  # 30/min is one token per 2 s; this refills the 10-token burst


async def test_auth_paths_are_rate_limited() -> None:
    async with httpx.AsyncClient(
        base_url=f"https://localhost:{HTTPS_PORT}", verify=trusted(), timeout=5.0
    ) as client:
        responses = [await client.get("/api/core/v1/auth/probe") for _ in range(REQUESTS)]
    statuses = [response.status_code for response in responses]

    # WATCH: give the bucket back so later tests are not throttled.
    await asyncio.sleep(BUCKET_REFILL_SECONDS)
    assert 429 in statuses
