"""`GET /v1/registry` (menu for the SPA) and `GET /manifest` (core's own, internal)."""

from importlib.metadata import version

from fastapi import APIRouter, Depends

from core.application.registry import GetRegistry
from hub_common.auth import require_scope
from hub_common.manifest import MenuItem, ServiceManifest

CORE_MENU = MenuItem(label="Tổng quan", path="/hub/core")


def build_registry_router(*, registry: GetRegistry) -> APIRouter:
    router = APIRouter(tags=["registry"])

    @router.get("/v1/registry", dependencies=[Depends(require_scope("hub:read"))])
    async def get_registry() -> dict[str, object]:
        entries = await registry()
        return {
            "services": [
                {
                    "name": e.name,
                    "title": e.title,
                    "icon": e.icon,
                    "order": e.order,
                    "status": e.status.value,
                    "menu": [{"label": m.label, "path": m.path} for m in e.menu],
                }
                for e in entries
            ]
        }

    # WATCH: không có tiền tố /v1 và gateway không route đường này; chỉ service khác trong mạng
    # Compose đọc được.
    @router.get("/manifest")
    async def manifest() -> ServiceManifest:
        return ServiceManifest(name="core", version=version("hub-core"), menu=[CORE_MENU])

    return router
