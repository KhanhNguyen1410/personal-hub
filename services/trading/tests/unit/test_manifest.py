"""The manifest the Hub reads to build the menu."""

from fastapi import FastAPI
from httpx import ASGITransport, AsyncClient

from trading.adapters.http.manifest import build_manifest_router


async def test_manifest_lists_chart_journal_and_account() -> None:
    app = FastAPI()
    app.include_router(build_manifest_router())

    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        body = (await client.get("/manifest")).json()

    assert body["name"] == "trading"
    assert body["version"]
    assert [(m["label"], m["path"]) for m in body["menu"]] == [
        ("Biểu đồ", "/hub/trading/chart"),
        ("Nhật ký lệnh", "/hub/trading/journal"),
        ("Tài khoản", "/hub/trading/account"),
    ]
