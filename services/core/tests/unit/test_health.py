"""The readiness probe is wired to the service database (probe behaviour: hub_common)."""

from collections.abc import AsyncIterator
from pathlib import Path

import pytest
from core_fakes import RecordingSignaler
from httpx import ASGITransport, AsyncClient

from core.adapters.keys.keyring import rotate
from core.bootstrap import create_app
from core.settings import CoreSettings
from hub_common.db import DatabaseSettings

UNREACHABLE_PORT = 1  # nothing listens here, so connecting fails at once


@pytest.fixture
async def client(tmp_path: Path) -> AsyncIterator[AsyncClient]:
    rotate(tmp_path)
    settings = CoreSettings(
        public_origin="http://hub.test",
        issuer="http://hub.test",
        keys_dir=tmp_path,
        mfa_required=False,
    )
    database = DatabaseSettings.model_validate(
        {
            "host": "127.0.0.1",
            "port": UNREACHABLE_PORT,
            "name": "hub",
            "user": "core_svc",
            "password": "irrelevant",
        }
    )
    app = create_app(settings, database, signaler=RecordingSignaler())
    transport = ASGITransport(app=app, raise_app_exceptions=False)
    async with AsyncClient(transport=transport, base_url="http://test") as http:
        yield http
    await app.state.engine.dispose()


async def test_readiness_is_503_when_database_is_down(client: AsyncClient) -> None:
    response = await client.get("/health/ready")

    assert response.status_code == 503
    assert response.headers["content-type"] == "application/problem+json"
    assert response.json()["type"] == "urn:hub:problem:not-ready"
    assert response.json()["checks"] == {"database": "fail"}
