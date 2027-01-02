"""`GET /v1/health`: which parts of the hub are up, as the last check saw them."""

from datetime import datetime

from fastapi import APIRouter, Depends
from pydantic import BaseModel, ConfigDict

from hub_common.auth import require_scope
from ops.application.queries import GetHealth

READ = Depends(require_scope("ops:read"))


class ComponentOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    component: str
    healthy: bool
    detail: str
    checked_at: datetime
    changed_at: datetime


class HealthOut(BaseModel):
    checked_at: datetime | None
    components: list[ComponentOut]


def build_health_router(get_health: GetHealth) -> APIRouter:
    router = APIRouter(prefix="/v1", tags=["health"], dependencies=[READ])

    @router.get("/health")
    async def health() -> HealthOut:
        view = await get_health()
        components = [ComponentOut.model_validate(status) for status in view.components]
        return HealthOut(checked_at=view.checked_at, components=components)

    return router
