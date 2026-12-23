"""What every process and every app does to be observable, in one call each."""

from collections.abc import Callable

from fastapi import FastAPI
from sqlalchemy.ext.asyncio import AsyncEngine

from hub_common.log import configure_logging
from hub_common.metrics import HttpMetricsMiddleware, start_metrics_server
from hub_common.otel import (
    ObservabilitySettings,
    configure_tracing,
    instrument_app,
    instrument_engine,
)


def observe_process(settings: ObservabilitySettings, *, log_level: str) -> Callable[[], None]:
    """Configure logs, metrics and traces; call the returned function when the process stops."""
    configure_logging(level=log_level)
    start_metrics_server(settings.metrics_port)
    return configure_tracing(settings)


def observe_app(app: FastAPI, engine: AsyncEngine | None = None) -> None:
    """Time and trace the requests of `app`, trace the queries of `engine`.

    Call it last in `create_app`.
    """
    if engine is not None:
        instrument_engine(engine)
    app.add_middleware(HttpMetricsMiddleware)
    instrument_app(app)
