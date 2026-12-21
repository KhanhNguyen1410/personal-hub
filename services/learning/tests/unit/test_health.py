"""Health endpoints, with a database that nobody listens on."""

from collections.abc import AsyncIterator
from pathlib import Path

import pytest
from httpx import ASGITransport, AsyncClient
from learning_api import ISSUER, JWKS_URL

from hub_common.auth import AuthSettings
from hub_common.db import DatabaseSettings
from hub_common.testing.tokens import TokenFactory
from learning.bootstrap import create_app
from learning.settings import LearningSettings

UNREACHABLE_PORT = 1  # nothing listens here, so connecting fails at once


@pytest.fixture
async def client(tmp_path: Path) -> AsyncIterator[AsyncClient]:
    database = DatabaseSettings.model_validate(
        {
            "host": "127.0.0.1",
            "port": UNREACHABLE_PORT,
            "name": "hub",
            "user": "learning_svc",
            "password": "irrelevant",
        }
    )
    app = create_app(
        LearningSettings(files_dir=tmp_path),
        database,
        AuthSettings(jwks_url=JWKS_URL, issuer=ISSUER),
        TokenFactory().key_source(),
    )
    transport = ASGITransport(app=app, raise_app_exceptions=False)
    async with AsyncClient(transport=transport, base_url="http://test") as http:
        yield http
    await app.state.engine.dispose()


async def test_liveness_does_not_touch_database(client: AsyncClient) -> None:
    response = await client.get("/health/live")

    assert response.status_code == 200
    assert response.json() == {"status": "ok"}


async def test_readiness_is_503_when_database_is_down(client: AsyncClient) -> None:
    response = await client.get("/health/ready")

    assert response.status_code == 503
    assert response.headers["content-type"] == "application/problem+json"
    assert response.json()["type"] == "urn:hub:problem:not-ready"
