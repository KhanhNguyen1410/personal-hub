"""Liveness and readiness probes. Not versioned and not routed by the gateway."""

import asyncio

from fastapi import APIRouter
from sqlalchemy import text
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.ext.asyncio import AsyncEngine

from learning.domain.errors import NotReadyError


def build_health_router(*, engine: AsyncEngine, timeout_seconds: float) -> APIRouter:
    """Build the probes.

    Args:
        engine: Engine that readiness checks with `SELECT 1`.
        timeout_seconds: Longest readiness waits for the database.

    Returns:
        Router with `GET /health/live` and `GET /health/ready`.
    """
    router = APIRouter(prefix="/health", tags=["health"])

    @router.get("/live")
    async def live() -> dict[str, str]:
        # LEARN: liveness chỉ trả lời "process còn sống"; chạm DB ở đây thì DB chết sẽ làm
        # orchestrator restart cả service, mà restart không sửa được DB.
        return {"status": "ok"}

    @router.get("/ready")
    async def ready() -> dict[str, str]:
        try:
            async with asyncio.timeout(timeout_seconds), engine.connect() as conn:
                await conn.execute(text("SELECT 1"))
        except (SQLAlchemyError, OSError, TimeoutError) as err:
            # WATCH: không đưa nội dung lỗi DB vào response, có thể chứa host và user.
            message = "database is not reachable"
            raise NotReadyError(message) from err
        return {"status": "ok"}

    return router
