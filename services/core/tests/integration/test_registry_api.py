"""`/v1/registry` and `/manifest` over HTTP."""

import pytest
from core_api import PASSWORD, Api

pytestmark = pytest.mark.integration


async def token(api: Api, username: str = "khanh") -> dict[str, str]:
    response = await api.client.post(
        "/v1/auth/login", json={"username": username, "password": PASSWORD}
    )
    return {"Authorization": f"Bearer {response.json()['access_token']}"}


async def test_registry_requires_hub_read(api: Api) -> None:
    await api.add_user("scopeless", ())

    assert (await api.client.get("/v1/registry")).status_code == 401
    forbidden = await api.client.get("/v1/registry", headers=await token(api, "scopeless"))
    assert forbidden.status_code == 403


async def test_registry_lists_configured_services_with_status(api: Api) -> None:
    await api.add_user()

    response = await api.client.get("/v1/registry", headers=await token(api))

    assert response.status_code == 200
    services = response.json()["services"]
    assert [s["name"] for s in services] == ["core", "ghost"]
    core, ghost = services
    assert core["status"] == "available"
    assert core["menu"] == [{"label": "Tổng quan", "path": "/hub/core"}]
    assert ghost["status"] == "unavailable"
    assert ghost["menu"] == []
    assert set(core) == {"name", "title", "icon", "order", "status", "menu"}


async def test_core_publishes_its_own_manifest(api: Api) -> None:
    response = await api.client.get("/manifest")

    assert response.status_code == 200
    body = response.json()
    assert body["name"] == "core"
    assert body["menu"] == [{"label": "Tổng quan", "path": "/hub/core"}]
