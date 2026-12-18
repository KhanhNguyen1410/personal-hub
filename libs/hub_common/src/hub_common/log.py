"""Structured logging: JSON on stdout, the same for structlog and the stdlib."""

import logging
import sys

import structlog
from structlog.typing import Processor


def configure_logging(*, level: str = "INFO", json: bool = True) -> None:
    """Send every log line, ours and the libraries', to stdout as JSON.

    Args:
        level: Lowest level kept, e.g. "INFO".
        json: JSON lines (default); False gives a readable console format for local work.
    """
    # LEARN: structlog làm bước "thêm field", logging chuẩn của Python làm bước "ghi ra đâu";
    # ProcessorFormatter nối hai bên để log của uvicorn/sqlalchemy cũng ra cùng định dạng.
    shared: list[Processor] = [
        structlog.contextvars.merge_contextvars,
        structlog.processors.add_log_level,
        structlog.processors.TimeStamper(fmt="iso", utc=True),
    ]
    renderer: Processor = (
        structlog.processors.JSONRenderer() if json else structlog.dev.ConsoleRenderer()
    )
    structlog.configure(
        processors=[*shared, structlog.stdlib.ProcessorFormatter.wrap_for_formatter],
        logger_factory=structlog.stdlib.LoggerFactory(),
        wrapper_class=structlog.stdlib.BoundLogger,
        cache_logger_on_first_use=False,
    )
    handler = logging.StreamHandler(sys.stdout)
    handler.setFormatter(
        structlog.stdlib.ProcessorFormatter(
            foreign_pre_chain=shared,
            processors=[
                structlog.stdlib.ProcessorFormatter.remove_processors_meta,
                structlog.processors.format_exc_info,
                renderer,
            ],
        )
    )
    root = logging.getLogger()
    root.handlers = [handler]
    root.setLevel(level.upper())
