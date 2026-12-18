"""Backoff over HTTP and in SQL."""

import asyncio
from datetime import UTC, datetime

import pytest
from core_api import PASSWORD, Api
from sqlalchemy import text

from core.adapters.db.login_attempts import SqlLoginAttempts

pytestmark = pytest.mark.integration

LOGIN = "/v1/auth/login"
BAD = {"username": "khanh", "password": "nope"}


async def test_blocked_login_is_429_with_retry_after(api: Api) -> None:
    await api.add_user()
    for _ in range(3):
        assert (await api.client.post(LOGIN, json=BAD)).status_code == 401

    blocked = await api.client.post(LOGIN, json={"username": "khanh", "password": PASSWORD})

    assert blocked.status_code == 429
    assert blocked.headers["content-type"] == "application/problem+json"
    assert blocked.headers["retry-after"] == "1"
    assert blocked.json()["type"] == "urn:hub:problem:login-backoff"
    assert "set-cookie" not in blocked.headers


async def test_concurrent_failures_are_all_counted(api: Api) -> None:
    # Straight at the repository: over HTTP, requests that start after the third failure are
    # (correctly) turned away as blocked and do not count.
    attempts = SqlLoginAttempts(api.engine)
    now = datetime(2026, 12, 18, 9, 0, tzinfo=UTC)

    await asyncio.gather(*(attempts.record_failure("203.0.113.5", now=now) for _ in range(5)))

    async with api.engine.connect() as conn:
        count = (
            await conn.execute(
                text(
                    "SELECT consecutive_failures FROM core.login_attempts "
                    "WHERE host(ip) = '203.0.113.5'"
                )
            )
        ).scalar_one()
    assert count == 5


async def test_state_survives_between_calls_and_clears(api: Api) -> None:
    attempts = SqlLoginAttempts(api.engine)
    now = datetime(2026, 12, 18, 9, 0, tzinfo=UTC)

    assert await attempts.get("203.0.113.9") is None
    first = await attempts.record_failure("203.0.113.9", now=now)
    again = await attempts.get("203.0.113.9")
    await attempts.clear("203.0.113.9")

    assert first.consecutive_failures == 1
    assert again == first
    assert await attempts.get("203.0.113.9") is None


async def test_unparseable_ip_is_refused_instead_of_pooled(api: Api) -> None:
    attempts = SqlLoginAttempts(api.engine)

    with pytest.raises(ValueError, match="not-an-ip"):
        await attempts.record_failure("not-an-ip", now=datetime.now(UTC))
