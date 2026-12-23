"""The request id: the only place that binds it or reads it back.

One id follows a request through HTTP, Temporal and every log line. It lives in three contexts at
once, because each has its own reader: `request_id_var` (our code), structlog's contextvars (log
lines) and OpenTelemetry baggage (carried through Temporal by `TracingInterceptor`).
"""

from collections.abc import Iterator
from contextlib import contextmanager
from contextvars import ContextVar
from typing import Final
from uuid import UUID

import structlog
from opentelemetry import baggage, context, propagate
from opentelemetry.trace.propagation.tracecontext import TraceContextTextMapPropagator

BAGGAGE_KEY: Final = "request_id"
UUID_TEXT_LENGTH: Final = 36

# JAVA≈: ContextVar ≈ ThreadLocal/MDC, nhưng gắn với asyncio task thay vì thread: mỗi task có bản
# sao riêng, nên hai request xen kẽ trên cùng một thread không thấy id của nhau.
request_id_var: ContextVar[str | None] = ContextVar("request_id", default=None)


def valid_request_id(candidate: object) -> str | None:
    """`candidate` in canonical form when it is a UUID, otherwise None."""
    # WATCH: id đi thẳng vào log, link cảnh báo và tin Telegram, nên chỉ nhận UUID chuẩn 36 ký tự.
    if not isinstance(candidate, str) or len(candidate) != UUID_TEXT_LENGTH:
        return None
    try:
        return str(UUID(candidate))
    except ValueError:
        return None


@contextmanager
def request_context(request_id: str) -> Iterator[None]:
    """Bind the id to `request_id_var`, to structlog's contextvars and to OTel baggage; undo all."""
    token = request_id_var.set(request_id)
    otel_token = context.attach(baggage.set_baggage(BAGGAGE_KEY, request_id))
    try:
        # LEARN: `bound_contextvars` trả lại giá trị cũ khi thoát; `unbind` thì xoá luôn, làm mất id
        # của khối bên ngoài khi hai khối lồng nhau.
        with structlog.contextvars.bound_contextvars(request_id=request_id):
            yield
    finally:
        context.detach(otel_token)
        request_id_var.reset(token)


def install_propagation() -> None:
    """Make W3C trace context the only thing read from, or added to, HTTP headers.

    WATCH: mặc định của OTel gồm cả baggage: client gửi header `baggage: request_id=...` là đổi được
    id nội bộ. Temporal vẫn mang baggage vì `TracingInterceptor` có propagator riêng.
    """
    propagate.set_global_textmap(TraceContextTextMapPropagator())


def request_id_from_baggage() -> str | None:
    """The id of the request that started this work; None when absent or not a UUID."""
    return valid_request_id(baggage.get_baggage(BAGGAGE_KEY))
