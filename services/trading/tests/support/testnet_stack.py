"""The running Compose stack as the testnet smoke tests see it: gateway, worker CLI, containers."""

import asyncio
import json
import os
import subprocess
import time
import uuid
from collections.abc import Awaitable, Callable, Iterator
from contextlib import contextmanager
from datetime import UTC, datetime
from pathlib import Path
from typing import Any, Final, Protocol

import httpx
import pytest

CERT: Final = Path("var/certs/localhost.crt")
HUB_ORIGIN: Final = f"https://localhost:{os.environ.get('HUB_GATEWAY_HTTPS_PORT', '8443')}"
REQUEST_TIMEOUT_SECONDS: Final = 15.0  # the kill switch waits 10 s for Temporal
PROFILES: Final = ("web", "learning", "engine", "trading", "trading-worker", "telegram")
COMPOSE: Final = [
    "docker",
    "compose",
    "--env-file",
    ".env",
    "-f",
    "deploy/compose/compose.yaml",
    *(arg for profile in PROFILES for arg in ("--profile", profile)),
]
COMPOSE_TIMEOUT_SECONDS: Final = 150
POLL_SECONDS: Final = 1.0
RELEASE_WAIT_SECONDS: Final = 180  # the sync takes a snapshot every minute
APPROVALS: Final = "/api/core/v1/approvals"
TRADING: Final = "/api/trading/v1"
WORKER_CLI: Final = ("python", "-m", "trading.adapters.temporal.cli")


class HaltProbe(Protocol):
    async def halted(self) -> bool: ...


async def require_not_halted(hub: HaltProbe) -> None:
    """Stop the smoke when trading is already halted: someone halted it for a reason."""
    # WATCH: smoke tự release một halt nó không bật là gỡ chốt an toàn của người khác (final
    # review S7). Dừng lại và để người xem sàn rồi release tay.
    if await hub.halted():
        pytest.fail(
            "trading is halted before the smoke started; check the exchange and release it by hand"
            " (Hub → Tài khoản → Bật lại giao dịch), then run again"
        )


class Compose:
    def __call__(self, *args: str) -> str:
        done = subprocess.run(  # fixed argv, no shell
            [*COMPOSE, *args],
            capture_output=True,
            text=True,
            check=True,
            timeout=COMPOSE_TIMEOUT_SECONDS,
        )
        return done.stdout

    def logs(self, service: str) -> str:
        # WATCH: `compose logs` trả stderr của container qua stderr của chính nó, nên phải gộp.
        done = subprocess.run(  # fixed argv, no shell
            [*COMPOSE, "logs", "--no-log-prefix", "--tail", "200", service],
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
            text=True,
            check=True,
            timeout=COMPOSE_TIMEOUT_SECONDS,
        )
        return done.stdout

    def worker_cli(self, *args: str) -> str:
        return self("exec", "-T", "trading-worker", *WORKER_CLI, *args).strip()

    def inspect(self) -> dict[str, Any]:
        account: dict[str, Any] = json.loads(self.worker_cli("inspect"))
        return account

    def force_signal(self, symbol: str, side: str) -> str:
        workflow_id = self.worker_cli("force-signal", "--symbol", symbol, "--side", side)
        # The candle time of a manual signal has one-second resolution: never two in one second.
        time.sleep(1)
        return workflow_id

    def is_up(self, service: str) -> bool:
        states = ("--status", "running", "--status", "restarting")
        return bool(self("ps", "--quiet", *states, service).strip())

    def require_worker(self) -> None:
        """Fail with the worker's own error when it cannot reach the exchange account."""
        try:
            self.inspect()
        except subprocess.CalledProcessError as error:
            lines = self.logs("trading-worker").splitlines()
            causes = [line for line in lines if "Error:" in line or "Failed:" in line]
            pytest.fail(
                "trading-worker is not usable: "
                f"{error.stderr.strip()}\nlast errors in its log:\n" + "\n".join(causes[-4:])
            )

    @contextmanager
    def stopped(self, service: str) -> Iterator[None]:
        was_up = self.is_up(service)
        self("stop", service)
        try:
            yield
        finally:
            if was_up:
                self("up", "-d", "--no-deps", service)


def candle_of(workflow_id: str) -> datetime:
    """`trading.trade.<SYMBOL>.<strategy>.<candle-open epoch>` → that instant."""
    return datetime.fromtimestamp(int(workflow_id.rsplit(".", 1)[1]), tz=UTC)


async def until[T](read: Callable[[], Awaitable[T | None]], *, within: float, what: str) -> T:
    deadline = time.monotonic() + within
    while time.monotonic() < deadline:
        found = await read()
        if found is not None:
            return found
        await asyncio.sleep(POLL_SECONDS)
    pytest.fail(f"{what}: nothing after {within:.0f} s")


class Hub:
    """The gateway as the dev user."""

    def __init__(self, client: httpx.AsyncClient, token: str) -> None:
        self.client = client
        self.headers = {"Authorization": f"Bearer {token}"}

    @classmethod
    async def login(cls, client: httpx.AsyncClient) -> Hub:
        response = await client.post(
            "/api/core/v1/auth/login",
            json={
                "username": os.environ.get("HUB_DEV_USERNAME", "khanh"),
                "password": os.environ.get("HUB_DEV_PASSWORD", "dev-password-change-me"),
            },
            headers={"Origin": HUB_ORIGIN},
        )
        assert response.status_code == 200, response.text
        return cls(client, response.json()["access_token"])

    async def get(self, path: str, **params: str) -> Any:
        response = await self.client.get(path, params=params, headers=self.headers)
        assert response.status_code == 200, response.text
        return response.json()

    async def post(self, path: str, body: dict[str, str] | None = None) -> httpx.Response:
        return await self.client.post(path, json=body, headers=self.headers)

    async def approval(self, workflow_id: str) -> dict[str, Any]:
        async def pending() -> dict[str, Any] | None:
            page = await self.get(APPROVALS, status="pending")
            return next((a for a in page["items"] if a["workflow_id"] == workflow_id), None)

        return await until(pending, within=60, what=f"pending approval of {workflow_id}")

    async def decided(self, approval_id: str, *, within: float) -> dict[str, Any]:
        async def read() -> dict[str, Any] | None:
            approval: dict[str, Any] = await self.get(f"{APPROVALS}/{approval_id}")
            return None if approval["status"] == "pending" else approval

        return await until(read, within=within, what=f"decision on approval {approval_id}")

    async def trade(self, workflow_id: str, status: str, *, within: float) -> dict[str, Any]:
        """The journal trade of that workflow, with its events, once it is `status`."""
        candle = candle_of(workflow_id)

        async def read() -> dict[str, Any] | None:
            page = await self.get(f"{TRADING}/trades", status=status)
            for item in page["items"]:
                opened = datetime.fromisoformat(item["candle_open_at"])
                if item["strategy"] == "manual" and opened == candle:
                    detail: dict[str, Any] = await self.get(f"{TRADING}/trades/{item['id']}")
                    return detail
            return None

        return await until(read, within=within, what=f"{status} trade of {workflow_id}")

    async def halted(self) -> bool:
        account = await self.get(f"{TRADING}/account")
        return bool(account["risk"]["halted"])

    async def kill(self) -> uuid.UUID:
        response = await self.post(f"{TRADING}/kill-switch")
        assert response.status_code == 202, response.text
        return uuid.UUID(response.json()["halt_id"])

    async def release(self) -> None:
        """Release the kill switch once a snapshot after the halt is clean."""
        refusals: list[str] = []

        async def released() -> bool | None:
            response = await self.post(f"{TRADING}/kill-switch/release")
            if response.status_code == 200:
                return True
            refusals.append(response.text)
            return None

        try:
            await until(released, within=RELEASE_WAIT_SECONDS, what="kill switch release")
        except pytest.fail.Exception:
            pytest.fail(f"kill switch not released, last answer: {refusals[-1:]}")
