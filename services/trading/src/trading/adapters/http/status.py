"""`GET /v1/status`: proves the gateway, the token and the scope reach this service.

The journal and account routes replace it as the smoke target in Task 6.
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
