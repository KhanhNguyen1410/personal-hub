"""Auth on the `learning` API, through `GET /v1/ping` until the real endpoints exist."""

import pytest
from learning_api import LearningApi

pytestmark = pytest.mark.integration


async def test_ping_without_token_is_401(api: LearningApi) -> None:
    response = await api.client.get("/v1/ping")

    assert response.status_code == 401


async def test_ping_with_only_hub_read_is_403(api: LearningApi) -> None:
    response = await api.client.get("/v1/ping", headers=api.auth("hub:read"))

    assert response.status_code == 403


async def test_ping_with_learning_read_is_200(api: LearningApi) -> None:
    response = await api.client.get("/v1/ping", headers=api.auth("learning:read"))

    assert response.status_code == 200
    assert response.json() == {"status": "ok"}
