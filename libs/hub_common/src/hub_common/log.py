"""Structured logging: JSON on stdout, the same for structlog and the stdlib."""

import logging
import re
import sys
from types import TracebackType
from typing import Final, override

import structlog
from opentelemetry import trace
from structlog.typing import EventDict, Processor, WrappedLogger

from hub_common.correlation import install_propagation

REDACTED: Final = "***"
# WATCH: `sign` chỉ khớp khi là cả từ (`X-BAPI-SIGN`, `sign`, `signature`); khớp chuỗi con sẽ che
# nhầm `design`, `assignee`.
SECRET_KEY_PATTERN: Final = re.compile(
    r"secret|api[_-]?key|passphrase|authorization|(?:^|[_-])sign(?:ature)?(?:$|[_-])",
    re.IGNORECASE,
)

CRASH_EVENT: Final = "process_crashed"
# Uvicorn gives these a handler of their own and stops them from reaching the root logger.
UVICORN_LOGGERS: Final = ("uvicorn", "uvicorn.error", "uvicorn.access")
ACCESS_LOGGER: Final = "uvicorn.access"
ACCESS_PATH_INDEX: Final = 2  # record.args = (client, method, path, http version, status)
QUIET_PATHS: Final = ("/health", "/metrics")
TELEMETRY_LOGGERS: Final = "opentelemetry"
REPORTED_MARK: Final = "_hub_reported"


def mark_reported(error: BaseException) -> None:
    """Say that `error` already has its log line, so the server's copy of it is dropped."""
    setattr(error, REPORTED_MARK, True)


class _NoiseFilter(logging.Filter):
    """Drops probes of `/health` and `/metrics`, and errors that were already logged."""

    @override
    def filter(self, record: logging.LogRecord) -> bool:
        if record.name == ACCESS_LOGGER:
            args = record.args
            path = args[ACCESS_PATH_INDEX] if isinstance(args, tuple) else ""
            return not str(path).startswith(QUIET_PATHS)
        if record.name.startswith(TELEMETRY_LOGGERS):
            # Export is best effort, and a dead Collector has an alert of its own.
            record.levelno = min(record.levelno, logging.WARNING)
            record.levelname = logging.getLevelName(record.levelno)
        # WATCH: uvicorn ghi lại lỗi 500 mà handler của ta đã ghi, nhưng ở ngoài request nên không
        # có request_id: một lỗi thành hai cảnh báo, một cái không tra được.
        error = record.exc_info[1] if isinstance(record.exc_info, tuple) else None
        return not getattr(error, REPORTED_MARK, False)


def _log_crash(
    kind: type[BaseException], error: BaseException, trace: TracebackType | None
) -> None:
    """`sys.excepthook`: the last words of a process, as one JSON line instead of a traceback."""
    if issubclass(kind, KeyboardInterrupt):
        sys.__excepthook__(kind, error, trace)
        return
    structlog.get_logger().critical(CRASH_EVENT, exc_info=(kind, error, trace))


def redact_secrets(_: WrappedLogger, __: str, event_dict: EventDict) -> EventDict:
    """Replace the value of any field whose name looks like a credential.

    LEARN: một lớp phòng thủ cuối cùng; code vẫn không được truyền bí mật vào log.
    """
    for key in event_dict:
        if key != "event" and SECRET_KEY_PATTERN.search(key):
            event_dict[key] = REDACTED
    return event_dict


def add_trace_ids(_: WrappedLogger, __: str, event_dict: EventDict) -> EventDict:
    """Name the current span, so that a log line leads to its trace."""
    span = trace.get_current_span().get_span_context()
    if span.is_valid:
        event_dict["trace_id"] = trace.format_trace_id(span.trace_id)
        event_dict["span_id"] = trace.format_span_id(span.span_id)
    return event_dict


def configure_logging(*, level: str = "INFO", json: bool = True) -> None:
    """Send every log line, ours and the libraries', to stdout as JSON.

    Args:
        level: Lowest level kept, e.g. "INFO".
        json: JSON lines (default); False gives a readable console format for local work.

    A process calls it twice: first with no argument, before it reads its settings, so that bad
    settings are reported as JSON too; then with the configured level.
    """
    install_propagation()
    # LEARN: structlog làm bước "thêm field", logging chuẩn của Python làm bước "ghi ra đâu";
    # ProcessorFormatter nối hai bên để log của uvicorn/sqlalchemy cũng ra cùng định dạng.
    shared: list[Processor] = [
        structlog.contextvars.merge_contextvars,
        add_trace_ids,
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
    handler.addFilter(_NoiseFilter())
    root = logging.getLogger()
    root.handlers = [handler]
    root.setLevel(level.upper())
    for name in UVICORN_LOGGERS:
        logger = logging.getLogger(name)
        logger.handlers = []
        logger.propagate = True
    sys.excepthook = _log_crash
