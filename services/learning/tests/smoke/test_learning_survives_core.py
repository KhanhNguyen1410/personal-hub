"""G2: `learning` keeps serving tokens that `core` signed while `core` is down.

WATCH: these tests stop the real `core` container. The `finally` blocks always start it again, so a
failed assertion cannot leave the stack broken for the tests (and e2e) that run after.
"""

import asyncio
import os
import ssl
import subprocess
import time
from collections.abc import AsyncIterator, Iterator
from contextlib import contextmanager
from pathlib import Path

import httpx
import pytest

pytestmark = pytest.mark.smoke

CERT = Path("var/certs/localhost.crt")
HUB_ORIGIN = f"https://localhost:{os.environ.get('HUB_GATEWAY_HTTPS_PORT', '8443')}"
COMPOSE = ["docker", "compose", "--env-file", ".env", "-f", "deploy/compose/compose.yaml"]
REQUEST_TIMEOUT_SECONDS = 5.0
COMPOSE_WAIT_SECONDS = 120
# `up --wait` has its own timeout; the process limit leaves room for it to report a clear error.
COMPOSE_PROCESS_TIMEOUT_SECONDS = COMPOSE_WAIT_SECONDS + 30
RECOVERY_SECONDS = 10
POLL_SECONDS = 0.5
TASKS = "/api/learning/v1/tasks"
DEAD_UPSTREAM = {502, 504}


def compose(*args: str) -> None:
    subprocess.run(  # fixed argv, no shell
        [*COMPOSE, *args],
        capture_output=True,
        text=True,
        check=True,
        timeout=COMPOSE_PROCESS_TIMEOUT_SECONDS,
    )


def start_and_wait(service: str) -> None:
    # `start`, not `up`: the same container again. `up` would rebuild it from compose.yaml alone and
    # drop what the observability overlay added.
    compose("start", "--wait", "--wait-timeout", str(COMPOSE_WAIT_SECONDS), service)


@contextmanager
def core_stopped() -> Iterator[None]:
    compose("stop", "core")
    try:
        yield
    finally:
        start_and_wait("core")


@pytest.fixture
async def gateway() -> AsyncIterator[httpx.AsyncClient]:
    # WATCH: không tạo SSLContext ở mức module: `make check` thu thập test smoke khi chưa có cert.
    async with httpx.AsyncClient(
        base_url=HUB_ORIGIN,
        verify=ssl.create_default_context(cafile=CERT),
        timeout=REQUEST_TIMEOUT_SECONDS,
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


async def test_learning_serves_valid_tokens_while_core_is_down(gateway: httpx.AsyncClient) -> None:
    headers = await bearer(gateway)
    # Loads the JWKS into the cache, so the next calls need no `core`.
    assert (await gateway.get(TASKS, params={"status": "todo"}, headers=headers)).status_code == 200

    with core_stopped():
        listed = await gateway.get(TASKS, params={"status": "todo"}, headers=headers)
        created = await gateway.post(TASKS, json={"title": "g2"}, headers=headers)
        # A failed POST has no id: assert on the statuses below instead of raising KeyError here.
        deleted = await gateway.delete(f"{TASKS}/{created.json().get('id')}", headers=headers)
        core = await gateway.get("/api/core/v1/me", headers=headers)

    assert (listed.status_code, created.status_code, deleted.status_code) == (200, 201, 204)
    # Proves `core` really is down, so the 200s above were not served by it.
    assert core.status_code in DEAD_UPSTREAM


async def test_learning_restarted_while_core_is_down_says_503_not_401(
    gateway: httpx.AsyncClient,
) -> None:
    headers = await bearer(gateway)

    with core_stopped():
        # A fresh process has no keys. 401 would make the SPA drop the session; it must be 503.
        compose("restart", "learning")
        start_and_wait("learning")
        cold = await gateway.get(TASKS, params={"status": "todo"}, headers=headers)

    deadline = time.monotonic() + RECOVERY_SECONDS
    recovered = await gateway.get(TASKS, params={"status": "todo"}, headers=headers)
    while recovered.status_code != 200 and time.monotonic() < deadline:
        await asyncio.sleep(POLL_SECONDS)
        recovered = await gateway.get(TASKS, params={"status": "todo"}, headers=headers)

    assert cold.status_code == 503
    assert cold.json()["type"] == "urn:hub:problem:auth-keys-unavailable"
    assert recovered.status_code == 200
