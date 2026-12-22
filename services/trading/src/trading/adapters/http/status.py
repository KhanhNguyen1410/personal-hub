"""`GET /v1/status`: proves the gateway, the token and the scope reach this service.

The smoke test reads `/v1/account` and `/v1/trades` since Task 6; this route stays as a cheap probe.
"""

from fastapi import APIRouter, Depends

from hub_common.auth import require_scope

READ = Depends(require_scope("trading:read"))


def build_status_router(environment: str) -> APIRouter:
    router = APIRouter(prefix="/v1", tags=["status"], dependencies=[READ])

    @router.get("/status")
    async def status() -> dict[str, str]:
        return {"service": "trading", "environment": environment}

    return router
