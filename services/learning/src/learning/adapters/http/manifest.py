"""`GET /manifest`: what the Hub reads to build its menu. Internal, not routed by the gateway."""

from importlib.metadata import version

from fastapi import APIRouter

from hub_common.manifest import MenuItem, ServiceManifest

MENU = [
    MenuItem(label="Bảng việc", path="/hub/learning/tasks"),
    MenuItem(label="Ghi chú", path="/hub/learning/notes"),
    MenuItem(label="Tài liệu", path="/hub/learning/documents"),
]


def build_manifest_router() -> APIRouter:
    router = APIRouter(tags=["manifest"])

    @router.get("/manifest")
    async def manifest() -> ServiceManifest:
        return ServiceManifest(name="learning", version=version("hub-learning"), menu=MENU)

    return router
