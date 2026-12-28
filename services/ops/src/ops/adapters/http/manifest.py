"""`GET /manifest`: what the Hub reads to build its menu. Internal, not routed by the gateway."""

from importlib.metadata import version

from fastapi import APIRouter

from hub_common.manifest import MenuItem, ServiceManifest

MENU = [
    MenuItem(label="Sức khoẻ", path="/hub/ops/health"),
    MenuItem(label="Sự cố", path="/hub/ops/incidents"),
    MenuItem(label="Lịch sử deploy", path="/hub/ops/deploys"),
]


def build_manifest_router() -> APIRouter:
    router = APIRouter(tags=["manifest"])

    @router.get("/manifest")
    async def manifest() -> ServiceManifest:
        return ServiceManifest(name="ops", version=version("hub-ops"), menu=MENU)

    return router
