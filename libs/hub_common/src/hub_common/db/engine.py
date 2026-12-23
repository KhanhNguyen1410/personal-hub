"""Engine factory shared by every service."""

from sqlalchemy.ext.asyncio import AsyncEngine, create_async_engine

from hub_common.db.settings import DatabaseSettings

MILLISECONDS_PER_SECOND = 1000
CLIENT_TIMEOUT_MARGIN_SECONDS = 1.0


def create_database_engine(settings: DatabaseSettings) -> AsyncEngine:
    """Create the async engine of a service; it connects lazily, on first use.

    Args:
        settings: Connection and pool settings.

    Returns:
        The engine. The caller owns it and must `await engine.dispose()` on shutdown.
    """
    # JAVA≈: engine = HikariDataSource; một engine cho mỗi process, không tạo mỗi request.
    # WATCH: `timeout` là chờ mở connection mới; `pool_timeout` là chờ mượn khi pool đầy
    # (mặc định 30s), tức là `connectionTimeout` của HikariCP.
    # WATCH: `statement_timeout` là phía server (Postgres huỷ query), `command_timeout` là phía
    # client (asyncpg bỏ chờ khi mạng treo). Client chờ lâu hơn 1s để lỗi của server đến trước.
    return create_async_engine(
        settings.url,
        pool_size=settings.pool_size,
        max_overflow=settings.max_overflow,
        # LEARN: ping trước khi cho mượn, để Postgres restart thì request không nhận socket chết.
        pool_pre_ping=True,
        pool_timeout=settings.pool_timeout_seconds,
        # WATCH: mặc định SQLAlchemy in giá trị bind (`[parameters: ...]`) vào lỗi, tức là vào log:
        # hash mật khẩu, hash refresh token.
        hide_parameters=True,
        connect_args={
            "timeout": settings.connect_timeout_seconds,
            "command_timeout": settings.statement_timeout_ms / MILLISECONDS_PER_SECOND
            + CLIENT_TIMEOUT_MARGIN_SECONDS,
            "server_settings": {"statement_timeout": str(settings.statement_timeout_ms)},
        },
    )
