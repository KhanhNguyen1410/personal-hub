"""The Hub behind the gateway, as the logged-in user of a smoke test."""

import asyncio
import os
import time
import uuid
from collections.abc import Awaitable, Callable
from datetime import UTC, datetime
from pathlib import Path
from typing import Any, Final

import httpx
import pytest

CERT: Final = Path("var/certs/localhost.crt")
HUB_ORIGIN: Final = f"https://localhost:{os.environ.get('HUB_GATEWAY_HTTPS_PORT', '8443')}"
REQUEST_TIMEOUT_SECONDS: Final = 15.0  # the kill switch waits 10 s for Temporal
POLL_SECONDS: Final = 1.0
RELEASE_WAIT_SECONDS: Final = 180  # the sync takes a snapshot every minute
APPROVALS: Final = "/api/core/v1/approvals"
TRADING: Final = "/api/trading/v1"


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

    async def approve(self, workflow_id: str) -> None:
        await self.decide(await self.approval(workflow_id), "approve")

    async def decide(self, approval: dict[str, Any], decision: str) -> None:
        path = f"{APPROVALS}/{approval['id']}/decision"
        response = await self.post(path, {"decision": decision})
        assert response.status_code == 200, response.text

    async def reject_what_is_pending(self) -> None:
        for approval in (await self.get(APPROVALS, status="pending"))["items"]:
            await self.decide(approval, "reject")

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
