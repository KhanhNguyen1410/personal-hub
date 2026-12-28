"""The manifest the Hub reads to build the menu."""

from fastapi import FastAPI
from httpx import ASGITransport, AsyncClient

from ops.adapters.http.manifest import build_manifest_router


async def test_manifest_lists_health_incidents_and_deploys() -> None:
    app = FastAPI()
    app.include_router(build_manifest_router())

    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        body = (await client.get("/manifest")).json()

    assert body["name"] == "ops"
    assert body["version"]
    assert [m["path"] for m in body["menu"]] == [
        "/hub/ops/health",
        "/hub/ops/incidents",
        "/hub/ops/deploys",
    ]
