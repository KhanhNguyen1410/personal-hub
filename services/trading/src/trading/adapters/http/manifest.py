"""`GET /manifest`: what the Hub reads to build its menu. Internal, not routed by the gateway."""

from importlib.metadata import version

from fastapi import APIRouter

from hub_common.manifest import MenuItem, ServiceManifest

MENU = [
    MenuItem(label="Biểu đồ", path="/hub/trading/chart"),
    MenuItem(label="Nhật ký lệnh", path="/hub/trading/journal"),
    MenuItem(label="Tài khoản", path="/hub/trading/account"),
]


def build_manifest_router() -> APIRouter:
    router = APIRouter(tags=["manifest"])

    @router.get("/manifest")
    async def manifest() -> ServiceManifest:
        return ServiceManifest(name="trading", version=version("hub-trading"), menu=MENU)

    return router
