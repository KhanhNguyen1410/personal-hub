"""`GET /v1/ping`: only proves auth works before the real endpoints exist. Task 3 removes it."""

from fastapi import APIRouter, Depends

from hub_common.auth import require_scope


def build_ping_router() -> APIRouter:
    router = APIRouter(prefix="/v1", tags=["ping"])

    @router.get("/ping", dependencies=[Depends(require_scope("learning:read"))])
    async def ping() -> dict[str, str]:
        return {"status": "ok"}

    return router
