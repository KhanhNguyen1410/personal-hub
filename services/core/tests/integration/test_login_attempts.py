"""Backoff over HTTP and in SQL."""

import asyncio
from collections import Counter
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


async def _failures_in_db(api: Api, ip: str) -> int | None:
    async with api.engine.connect() as conn:
        return (
            await conn.execute(
                text("SELECT consecutive_failures FROM core.login_attempts WHERE host(ip) = :ip"),
                {"ip": ip},
            )
        ).scalar_one_or_none()


async def test_concurrent_reservations_admit_three_and_refuse_the_rest(api: Api) -> None:
    attempts = SqlLoginAttempts(api.engine)
    now = datetime(2026, 12, 18, 9, 0, tzinfo=UTC)

    results = await asyncio.gather(*(attempts.reserve("203.0.113.5", now=now) for _ in range(5)))

    assert sum(r is None for r in results) == 3
    assert sum(isinstance(r, datetime) for r in results) == 2
    assert await _failures_in_db(api, "203.0.113.5") == 3


async def test_parallel_wrong_passwords_over_http_get_three_401_then_429(api: Api) -> None:
    await api.add_user()

    responses = await asyncio.gather(*(api.client.post(LOGIN, json=BAD) for _ in range(10)))

    assert Counter(r.status_code for r in responses) == Counter({429: 7, 401: 3})


async def test_reserve_racing_with_clear_never_fails(api: Api) -> None:
    attempts = SqlLoginAttempts(api.engine)
    now = datetime(2026, 12, 18, 9, 0, tzinfo=UTC)
    ip = "203.0.113.7"

    results = await asyncio.gather(
        *(attempts.reserve(ip, now=now) for _ in range(20)),
        *(attempts.clear(ip) for _ in range(20)),
        return_exceptions=True,
    )

    assert not [r for r in results if isinstance(r, Exception)]


async def test_state_survives_between_calls_and_clears(api: Api) -> None:
    attempts = SqlLoginAttempts(api.engine)
    now = datetime(2026, 12, 18, 9, 0, tzinfo=UTC)

    assert await _failures_in_db(api, "203.0.113.9") is None
    assert await attempts.reserve("203.0.113.9", now=now) is None
    assert await _failures_in_db(api, "203.0.113.9") == 1
    await attempts.clear("203.0.113.9")

    assert await _failures_in_db(api, "203.0.113.9") is None


async def test_unparseable_ip_is_refused_instead_of_pooled(api: Api) -> None:
    attempts = SqlLoginAttempts(api.engine)

    with pytest.raises(ValueError, match="not-an-ip"):
        await attempts.reserve("not-an-ip", now=datetime.now(UTC))
