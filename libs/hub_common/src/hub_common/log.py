"""Structured logging: JSON on stdout, the same for structlog and the stdlib."""

import logging
import re
import sys
from typing import Final

import structlog
from structlog.typing import EventDict, Processor, WrappedLogger

REDACTED: Final = "***"
# WATCH: `sign` chỉ khớp khi là cả từ (`OK-ACCESS-SIGN`, `sign`, `signature`); khớp chuỗi con sẽ che
# nhầm `design`, `assignee`.
SECRET_KEY_PATTERN: Final = re.compile(
    r"secret|api[_-]?key|passphrase|authorization|(?:^|[_-])sign(?:ature)?(?:$|[_-])",
    re.IGNORECASE,
)


def redact_secrets(_: WrappedLogger, __: str, event_dict: EventDict) -> EventDict:
    """Replace the value of any field whose name looks like a credential.

    LEARN: một lớp phòng thủ cuối cùng; code vẫn không được truyền bí mật vào log.
    """
    for key in event_dict:
        if key != "event" and SECRET_KEY_PATTERN.search(key):
            event_dict[key] = REDACTED
    return event_dict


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
        redact_secrets,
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
