"""Engine factory shared by every service."""

from sqlalchemy.ext.asyncio import AsyncEngine, create_async_engine

from hub_common.db.settings import DatabaseSettings


def create_database_engine(settings: DatabaseSettings) -> AsyncEngine:
    """Create the async engine of a service; it connects lazily, on first use.

    Args:
        settings: Connection and pool settings.

    Returns:
        The engine. The caller owns it and must `await engine.dispose()` on shutdown.
    """
    # JAVA≈: engine = HikariDataSource; một engine cho mỗi process, không tạo mỗi request.
    # WATCH: đây là timeout khi mở connection mới. Chờ mượn từ pool đã đầy là `pool_timeout`
    # (mặc định 30s), tức là `connectionTimeout` của HikariCP.
    return create_async_engine(
        settings.url,
        pool_size=settings.pool_size,
        max_overflow=settings.max_overflow,
        # LEARN: ping trước khi cho mượn, để Postgres restart thì request không nhận socket chết.
        pool_pre_ping=True,
        connect_args={"timeout": settings.connect_timeout_seconds},
    )
