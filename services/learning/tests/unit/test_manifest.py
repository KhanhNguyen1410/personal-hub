"""The manifest the Hub reads to build the menu."""

from fastapi import FastAPI
from httpx import ASGITransport, AsyncClient

from learning.adapters.http.manifest import build_manifest_router


async def test_manifest_lists_the_three_pages_in_order() -> None:
    app = FastAPI()
    app.include_router(build_manifest_router())

    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        body = (await client.get("/manifest")).json()

    assert body["name"] == "learning"
    assert body["version"]
    assert [(m["label"], m["path"]) for m in body["menu"]] == [
        ("Bảng việc", "/hub/learning/tasks"),
        ("Ghi chú", "/hub/learning/notes"),
        ("Tài liệu", "/hub/learning/documents"),
    ]
