"""Auth on the `ops` API."""

import pytest
from ops_api import OpsApi

pytestmark = pytest.mark.integration


async def test_health_page_needs_the_read_scope(api: OpsApi) -> None:
    anonymous = await api.client.get("/v1/health")
    wrong_scope = await api.client.get("/v1/health", headers=api.auth("hub:read"))

    assert anonymous.status_code == 401
    assert wrong_scope.status_code == 403


async def test_health_page_is_empty_before_the_first_check(api: OpsApi) -> None:
    response = await api.client.get("/v1/health", headers=api.auth("ops:read"))

    assert response.status_code == 200
    assert response.json() == {"checked_at": None, "components": []}
