"""Readiness check for the service database."""

from sqlalchemy import text
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.ext.asyncio import AsyncEngine

from hub_common.web.health import ReadinessCheck, ReadinessError


def database_check(engine: AsyncEngine) -> ReadinessCheck:
    """Build a check that runs `SELECT 1` on `engine`.

    Args:
        engine: The service engine.

    Returns:
        A check raising `ReadinessError` when the database is unreachable.
    """

    async def check() -> None:
        try:
            async with engine.connect() as conn:
                await conn.execute(text("SELECT 1"))
        except (SQLAlchemyError, OSError) as err:
            message = "database is not reachable"
            raise ReadinessError(message) from err

    return check
