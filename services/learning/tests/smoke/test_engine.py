"""P3 acceptance on the running stack (profile `engine`): `make engine-smoke`.

WATCH: these tests start real morning-plan workflows, which read EVERY overdue task of the stack.
Only `test_workflow_resumes_after_worker_is_killed` approves, and it expects the overdue tasks that
already existed to move too; the others reject or let the approval expire, so no date changes.
They also stop containers (worker, Temporal); `finally` always starts them again.
"""

import asyncio
import json
import os
import ssl
import subprocess
import time
import uuid
from collections.abc import AsyncIterator, Iterator
from contextlib import contextmanager
from datetime import UTC, date, datetime, timedelta
from pathlib import Path
from typing import Any

import httpx
import pytest

from hub_common.temporal.time import business_date

pytestmark = pytest.mark.smoke

CERT = Path("var/certs/localhost.crt")
HUB_ORIGIN = f"https://localhost:{os.environ.get('HUB_GATEWAY_HTTPS_PORT', '8443')}"
COMPOSE = [
    "docker",
    "compose",
    "--env-file",
    ".env",
    "-f",
    "deploy/compose/compose.yaml",
    "--profile",
    "engine",
    "--profile",
    "learning",
]
REQUEST_TIMEOUT_SECONDS = 10.0
COMPOSE_WAIT_SECONDS = 120
COMPOSE_PROCESS_TIMEOUT_SECONDS = COMPOSE_WAIT_SECONDS + 30
PENDING_WAIT_SECONDS = 30
RESULT_WAIT_SECONDS = 90
POLL_SECONDS = 0.5
SHORT_TTL_SECONDS = 30  # core's minimum
RACE_ROUNDS = 10
APPROVALS = "/api/core/v1/approvals"
TASKS = "/api/learning/v1/tasks"
OPEN_COLUMNS = ("todo", "doing")


def compose(*args: str, timeout: float = COMPOSE_PROCESS_TIMEOUT_SECONDS) -> str:
    done = subprocess.run(  # fixed argv, no shell
        [*COMPOSE, *args], capture_output=True, text=True, check=True, timeout=timeout
    )
    return done.stdout


def start_morning_plan(ttl_seconds: int | None = None) -> str:
    env = ["-e", f"HUB_LEARNING_MORNING_APPROVAL_TTL_SECONDS={ttl_seconds}"] if ttl_seconds else []
    command = ["python", "-m", "learning.adapters.temporal.cli", "run-now"]
    workflow_id = compose("exec", "-T", *env, "learning-worker", *command).strip()
    # The manual id has one-second resolution: never start two in the same second.
    time.sleep(1)
    return workflow_id


def workflow_result(workflow_id: str) -> dict[str, Any]:
    """Blocks until the workflow closes (the CLI waits), then returns its result."""
    out = compose(
        "run", "--rm", "--no-deps", "-T", "temporal-namespace",
        "temporal", "--address", "temporal:7233", "workflow", "result",
        "--workflow-id", workflow_id, "--namespace", "hub", "--output", "json",
        timeout=RESULT_WAIT_SECONDS,
    )  # fmt: skip
    body: dict[str, Any] = json.loads(out)
    assert body["status"] == "COMPLETED", body
    result: dict[str, Any] = body["result"]
    return result


def bot_token() -> str:
    """A token of the `telegram-bot` client, fetched where its secret lives (core's env)."""
    script = (
        "import os, httpx; r = httpx.post('http://localhost:8000/v1/auth/token', data={"
        "'grant_type': 'client_credentials', 'client_id': 'telegram-bot', "
        "'client_secret': os.environ['HUB_SERVICE_SECRET_TELEGRAM_BOT'], "
        "'scope': 'approval:decide'}); r.raise_for_status(); print(r.json()['access_token'])"
    )
    return compose("exec", "-T", "core", "python", "-c", script).strip()


def core_ready() -> str:
    script = (
        "import urllib.request as u; "
        "print(u.urlopen('http://127.0.0.1:8000/health/ready', timeout=3).status)"
    )
    return compose("exec", "-T", "core", "python", "-c", script).strip()


@contextmanager
def stopped(service: str, *, kill: bool = False) -> Iterator[None]:
    compose("kill" if kill else "stop", service)
    try:
        yield
    finally:
        # `start`, not `up`: see `start_and_wait` in test_learning_survives_core.py.
        compose("start", "--wait", "--wait-timeout", str(COMPOSE_WAIT_SECONDS), service)


def today() -> date:
    return business_date(datetime.now(UTC))


@pytest.fixture
async def gateway() -> AsyncIterator[httpx.AsyncClient]:
    async with httpx.AsyncClient(
        base_url=HUB_ORIGIN,
        verify=ssl.create_default_context(cafile=CERT),
        timeout=REQUEST_TIMEOUT_SECONDS,
    ) as client:
        yield client


@pytest.fixture
async def user(gateway: httpx.AsyncClient) -> dict[str, str]:
    login = await gateway.post(
        "/api/core/v1/auth/login",
        json={
            "username": os.environ.get("HUB_DEV_USERNAME", "khanh"),
            "password": os.environ.get("HUB_DEV_PASSWORD", "dev-password-change-me"),
        },
        headers={"Origin": HUB_ORIGIN},
    )
    assert login.status_code == 200, login.text
    return {"Authorization": f"Bearer {login.json()['access_token']}"}


@pytest.fixture
async def overdue_task(
    gateway: httpx.AsyncClient, user: dict[str, str]
) -> AsyncIterator[dict[str, Any]]:
    """One task due yesterday, deleted afterwards."""
    created = await gateway.post(
        TASKS,
        json={
            "title": f"engine-smoke {uuid.uuid4().hex[:8]}",
            "status": "todo",
            "due_date": str(today() - timedelta(days=1)),
        },
        headers=user,
    )
    assert created.status_code == 201, created.text
    task: dict[str, Any] = created.json()
    yield task
    await gateway.delete(f"{TASKS}/{task['id']}", headers=user)


async def overdue_count(gateway: httpx.AsyncClient, user: dict[str, str]) -> int:
    count = 0
    for column in OPEN_COLUMNS:
        cursor: str | None = None
        while True:
            params: dict[str, str | int] = {"status": column, "limit": 100}
            if cursor:
                params["cursor"] = cursor
            page = (await gateway.get(TASKS, params=params, headers=user)).json()
            count += sum(1 for t in page["items"] if t["due_date"] and t["due_date"] < str(today()))
            cursor = page["next_cursor"]
            if not cursor:
                break
    return count


async def pending_approval(
    gateway: httpx.AsyncClient, user: dict[str, str], workflow_id: str
) -> dict[str, Any]:
    deadline = time.monotonic() + PENDING_WAIT_SECONDS
    while time.monotonic() < deadline:
        page = await gateway.get(APPROVALS, params={"status": "pending"}, headers=user)
        for item in page.json()["items"]:
            if item["workflow_id"] == workflow_id:
                found: dict[str, Any] = item
                return found
        await asyncio.sleep(POLL_SECONDS)
    pytest.fail(f"no pending approval for {workflow_id} after {PENDING_WAIT_SECONDS} s")


async def decide(
    gateway: httpx.AsyncClient, approval_id: str, token: dict[str, str], decision: str
) -> httpx.Response:
    return await gateway.post(
        f"{APPROVALS}/{approval_id}/decision", json={"decision": decision}, headers=token
    )


async def test_workflow_resumes_after_worker_is_killed(
    gateway: httpx.AsyncClient, user: dict[str, str], overdue_task: dict[str, Any]
) -> None:
    expected = await overdue_count(gateway, user)
    workflow_id = start_morning_plan()
    approval = await pending_approval(gateway, user, workflow_id)

    with stopped("learning-worker", kill=True):
        # core commits, then its signal waits in Temporal for a worker.
        answer = await decide(gateway, approval["id"], user, "approve")
        assert answer.status_code == 200, answer.text

    result = await asyncio.to_thread(workflow_result, workflow_id)
    task = (await gateway.get(f"{TASKS}/{overdue_task['id']}", headers=user)).json()
    assert (result["approval"], result["rescheduled"]) == ("approved", expected)
    assert task["due_date"] == str(today())


async def test_concurrent_hub_and_telegram_decisions_only_one_succeeds(
    gateway: httpx.AsyncClient, user: dict[str, str], overdue_task: dict[str, Any]
) -> None:
    bot = {"Authorization": f"Bearer {await asyncio.to_thread(bot_token)}"}
    for _ in range(RACE_ROUNDS):
        workflow_id = start_morning_plan()
        approval = await pending_approval(gateway, user, workflow_id)

        # Both reject: whoever wins, no task date changes on the stack.
        answers = await asyncio.gather(
            decide(gateway, approval["id"], user, "reject"),
            decide(gateway, approval["id"], bot, "reject"),
        )

        codes = sorted(answer.status_code for answer in answers)
        assert codes == [200, 409], [answer.text for answer in answers]
        result = await asyncio.to_thread(workflow_result, workflow_id)
        assert (result["approval"], result["rescheduled"]) == ("rejected", 0)
    assert overdue_task["due_date"] < str(today())


async def test_unanswered_approval_is_rejected_when_it_expires(
    gateway: httpx.AsyncClient, user: dict[str, str], overdue_task: dict[str, Any]
) -> None:
    workflow_id = start_morning_plan(ttl_seconds=SHORT_TTL_SECONDS)
    approval = await pending_approval(gateway, user, workflow_id)

    result = await asyncio.to_thread(workflow_result, workflow_id)

    final = (await gateway.get(f"{APPROVALS}/{approval['id']}", headers=user)).json()
    assert (result["approval"], result["rescheduled"], final["status"]) == (
        "expired",
        0,
        "expired",
    )
    task = (await gateway.get(f"{TASKS}/{overdue_task['id']}", headers=user)).json()
    assert task["due_date"] == overdue_task["due_date"]


async def test_core_keeps_serving_logins_when_temporal_is_down(
    gateway: httpx.AsyncClient,
) -> None:
    with stopped("temporal"):
        started = time.monotonic()
        login = await gateway.post(
            "/api/core/v1/auth/login",
            json={
                "username": os.environ.get("HUB_DEV_USERNAME", "khanh"),
                "password": os.environ.get("HUB_DEV_PASSWORD", "dev-password-change-me"),
            },
            headers={"Origin": HUB_ORIGIN},
        )
        elapsed = time.monotonic() - started
        # Readiness is internal (not routed by the gateway): ask from inside the container.
        ready = await asyncio.to_thread(core_ready)

    assert login.status_code == 200, login.text
    assert elapsed < REQUEST_TIMEOUT_SECONDS
    assert ready == "200"
