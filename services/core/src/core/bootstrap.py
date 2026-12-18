"""Composition root: the only place that builds concrete objects and wires them together."""

from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

from fastapi import FastAPI

from core.adapters.http.health import build_health_router
from core.domain.errors import NotReadyError
from core.settings import CoreSettings
from hub_common.db import DatabaseSettings, create_database_engine
from hub_common.log import configure_logging
from hub_common.web import ProblemSpec, RequestIdMiddleware, install_problem_handlers

PROBLEMS: dict[type[Exception], ProblemSpec] = {
    NotReadyError: ProblemSpec(status=503, slug="not-ready", title="Service not ready"),
}


def create_app(
    settings: CoreSettings | None = None, database: DatabaseSettings | None = None
) -> FastAPI:
    """Build the FastAPI app; uvicorn calls this with `--factory`.

    Args:
        settings: Service settings; read from `HUB_CORE_*` when omitted.
        database: Database settings; read from `HUB_DB_*` when omitted.

    Returns:
        The app. Its engine is in `app.state.engine` and is disposed on shutdown.
    """
    # WATCH: BaseSettings() đọc env; thiếu biến bắt buộc thì ValidationError ngay ở đây.
    settings = settings or CoreSettings()
    database = database or DatabaseSettings()
    configure_logging(level=settings.log_level)
    # LEARN: engine tạo ngay (nó chỉ kết nối khi dùng lần đầu) để test không cần chạy lifespan;
    # lifespan chỉ lo phần dọn dẹp.
    engine = create_database_engine(database)

    @asynccontextmanager
    async def lifespan(_: FastAPI) -> AsyncIterator[None]:
        yield
        await engine.dispose()

    app = FastAPI(lifespan=lifespan, title="hub core")
    app.state.engine = engine
    app.add_middleware(RequestIdMiddleware)
    install_problem_handlers(app, PROBLEMS)
    app.include_router(
        build_health_router(engine=engine, timeout_seconds=settings.readiness_timeout_seconds)
    )
    return app
