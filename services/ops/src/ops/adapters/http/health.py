"""`GET /v1/health`: which parts of the hub are up, as the last check saw them."""

from datetime import datetime

from fastapi import APIRouter, Depends
from pydantic import BaseModel

from hub_common.auth import require_scope

READ = Depends(require_scope("ops:read"))


class ComponentOut(BaseModel):
    component: str
    healthy: bool
    detail: str
    checked_at: datetime
    changed_at: datetime


class HealthOut(BaseModel):
    checked_at: datetime | None
    components: list[ComponentOut]


def build_health_router() -> APIRouter:
    router = APIRouter(prefix="/v1", tags=["health"], dependencies=[READ])

    @router.get("/health")
    async def health() -> HealthOut:
        # Nothing checks yet, and that is what the answer says; Task 3 reads the stored statuses.
        return HealthOut(checked_at=None, components=[])

    return router
