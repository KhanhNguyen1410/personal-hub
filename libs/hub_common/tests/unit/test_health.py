"""The shared liveness and readiness probes."""

import asyncio
from collections.abc import AsyncIterator, Mapping

import pytest
from fastapi import FastAPI
from httpx import ASGITransport, AsyncClient
from sqlalchemy.ext.asyncio import create_async_engine

from hub_common.db import database_check
from hub_common.web import ProblemSpec, install_problem_handlers
from hub_common.web.health import ReadinessCheck, ReadinessError, health_router

TIMEOUT_SECONDS = 0.05
SLOW_SECONDS = 1.0
UNREACHABLE_DSN = "postgresql+asyncpg://user:secret@127.0.0.1:1/hub"  # nothing listens on port 1


async def _ok() -> None:
    return None


async def _broken() -> None:
    message = "password=hunter2 at db.internal"
    raise ReadinessError(message)


async def _slow() -> None:
    await asyncio.sleep(SLOW_SECONDS)


def _client(checks: Mapping[str, ReadinessCheck]) -> AsyncClient:
    app = FastAPI()
    install_problem_handlers(app, dict[type[Exception], ProblemSpec]())
    app.include_router(health_router(checks=checks, timeout_seconds=TIMEOUT_SECONDS))
    transport = ASGITransport(app=app, raise_app_exceptions=False)
    return AsyncClient(transport=transport, base_url="http://test")


@pytest.fixture
async def healthy() -> AsyncIterator[AsyncClient]:
    async with _client({"database": _ok, "other": _ok}) as http:
        yield http


async def test_liveness_is_ok_without_running_checks() -> None:
    async with _client({"database": _broken}) as http:
        response = await http.get("/health/live")

    assert response.status_code == 200
    assert response.json() == {"status": "ok"}


async def test_readiness_is_200_when_every_check_passes(healthy: AsyncClient) -> None:
    response = await healthy.get("/health/ready")

    assert response.status_code == 200
    assert response.json() == {"status": "ok", "checks": {"database": "ok", "other": "ok"}}


async def test_readiness_is_503_problem_when_a_check_fails() -> None:
    async with _client({"database": _broken, "other": _ok}) as http:
        response = await http.get("/health/ready")

    body = response.json()
    assert response.status_code == 503
    assert response.headers["content-type"] == "application/problem+json"
    assert body["type"] == "urn:hub:problem:not-ready"
    assert body["checks"] == {"database": "fail", "other": "ok"}
    assert "hunter2" not in response.text


async def test_readiness_counts_a_check_slower_than_the_timeout_as_failed() -> None:
    async with _client({"slow": _slow}) as http:
        response = await http.get("/health/ready")

    assert response.status_code == 503
    assert response.json()["checks"] == {"slow": "fail"}


async def test_health_endpoints_are_not_under_a_version_prefix(healthy: AsyncClient) -> None:
    assert (await healthy.get("/v1/health/live")).status_code == 404


async def test_database_check_raises_readiness_error_when_database_is_down() -> None:
    engine = create_async_engine(UNREACHABLE_DSN)
    try:
        with pytest.raises(ReadinessError):
            await database_check(engine)()
    finally:
        await engine.dispose()
