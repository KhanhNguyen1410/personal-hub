"""`learning` behind Traefik, with a token that the real `core` signed."""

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


async def test_dev_user_token_from_core_is_accepted_by_learning(gateway: httpx.AsyncClient) -> None:
    response = await gateway.get(
        "/api/learning/v1/tasks", params={"status": "todo"}, headers=await bearer(gateway)
    )

    assert response.status_code == 200


async def test_task_can_be_created_moved_and_deleted_through_the_gateway(
    gateway: httpx.AsyncClient,
) -> None:
    headers = await bearer(gateway)
    base = "/api/learning/v1/tasks"

    created = await gateway.post(base, json={"title": "smoke"}, headers=headers)
    task_id = created.json()["id"]
    moved = await gateway.post(
        f"{base}/{task_id}/move", json={"status": "doing", "after_id": None}, headers=headers
    )
    deleted = await gateway.delete(f"{base}/{task_id}", headers=headers)
    gone = await gateway.get(f"{base}/{task_id}", headers=headers)

    assert (created.status_code, moved.status_code, deleted.status_code, gone.status_code) == (
        201,
        200,
        204,
        404,
    )
    assert moved.json()["status"] == "doing"


async def test_registry_lists_learning_as_available(gateway: httpx.AsyncClient) -> None:
    headers = await bearer(gateway)
    deadline = time.monotonic() + REGISTRY_WAIT_SECONDS
    learning: dict[str, object] = {}
    while time.monotonic() < deadline:
        services = (await gateway.get("/api/core/v1/registry", headers=headers)).json()["services"]
        learning = next((s for s in services if s["name"] == "learning"), {})
        if learning.get("status") == "available":
            break
        await asyncio.sleep(POLL_SECONDS)

    assert learning["status"] == "available"
    assert [m["path"] for m in learning["menu"]] == [  # type: ignore[attr-defined]
        "/hub/learning/tasks",
        "/hub/learning/notes",
        "/hub/learning/documents",
    ]
