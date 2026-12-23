"""OpenTelemetry tracing: best effort, and nothing private on a span.

# JAVA≈: Micrometer Tracing + OTel bridge. Spring tự nối RestTemplate, JDBC, controller; ở đây mỗi
# app, engine, client được nối bằng tay, để không có gì (client của sàn) bị nối ngoài ý muốn.
"""

import threading
from collections.abc import Callable
from typing import Any, Final

import httpx
from fastapi import FastAPI
from opentelemetry import metrics, trace
from opentelemetry.exporter.otlp.proto.http.trace_exporter import OTLPSpanExporter
from opentelemetry.instrumentation.fastapi import FastAPIInstrumentor
from opentelemetry.instrumentation.httpx import HTTPXClientInstrumentor, RequestInfo
from opentelemetry.instrumentation.sqlalchemy.engine import EngineTracer
from opentelemetry.sdk.resources import SERVICE_NAME, Resource
from opentelemetry.sdk.trace import TracerProvider
from opentelemetry.sdk.trace.export import BatchSpanProcessor
from opentelemetry.sdk.trace.sampling import ALWAYS_ON
from opentelemetry.trace import Span
from sqlalchemy.ext.asyncio import AsyncEngine
from starlette.types import ASGIApp, Receive, Scope, Send

from hub_common.otel.settings import ObservabilitySettings

REQUEST_ID_ATTRIBUTE: Final = "hub.request_id"
EXPORT_TIMEOUT_SECONDS: Final = 2
SHUTDOWN_TIMEOUT_SECONDS: Final = 2
UNTRACED_URLS: Final = "health,metrics"
WITHHELD: Final = "-"


def configure_tracing(settings: ObservabilitySettings) -> Callable[[], None]:
    """Install the global tracer provider; returns shutdown() (flushes for at most 2 s).

    Without `traces_endpoint` spans are still made, only not exported: log lines get a `trace_id`
    and `request_id` can cross a workflow (`TracingInterceptor` passes headers on only then).
    """
    provider = _provider(settings.service_name)
    if settings.traces_endpoint is None:
        return lambda: None
    # LEARN: BatchSpanProcessor gom span vào hàng đợi trong RAM, một thread riêng gửi đi. Hàng đợi
    # đầy thì bỏ span cũ chứ không chặn request.
    exporter = OTLPSpanExporter(settings.traces_endpoint, timeout=EXPORT_TIMEOUT_SECONDS)
    processor = BatchSpanProcessor(exporter)
    provider.add_span_processor(processor)

    def shutdown() -> None:
        # WATCH: processor.shutdown() chờ tới 30 s khi Collector im lặng, lâu hơn stop_grace_period
        # của Compose. Cho nó 2 s ở một daemon thread rồi bỏ.
        flush = threading.Thread(target=processor.shutdown, daemon=True)
        flush.start()
        flush.join(SHUTDOWN_TIMEOUT_SECONDS)

    return shutdown


def _provider(service_name: str) -> TracerProvider:
    """The process-wide provider; OpenTelemetry accepts only one."""
    current = trace.get_tracer_provider()
    if isinstance(current, TracerProvider):
        return current
    # `shutdown_on_exit` would wait for a dead Collector at exit; the caller shuts down instead.
    # ALWAYS_ON: the default follows the caller, so `traceparent: ...-00` would switch tracing off.
    provider = TracerProvider(
        resource=Resource.create({SERVICE_NAME: service_name}),
        sampler=ALWAYS_ON,
        shutdown_on_exit=False,
    )
    trace.set_tracer_provider(provider)
    return provider


def tag_request_id(request_id: str) -> None:
    """Put the request id on the current span, so a trace can be found by it."""
    trace.get_current_span().set_attribute(REQUEST_ID_ATTRIBUTE, request_id)


def instrument_app(app: FastAPI) -> None:
    """One span per request, except probes. Call it last in `create_app`."""
    FastAPIInstrumentor.instrument_app(
        app,
        server_request_hook=_hide_server_details,
        excluded_urls=UNTRACED_URLS,
        exclude_spans=["receive", "send"],
    )
    # Outside the instrumentation, which is itself outside every middleware added to the app.
    build = app.build_middleware_stack
    app.build_middleware_stack = lambda: _ReadableHeaders(build())  # type: ignore[method-assign]


class _ReadableHeaders:
    """Drops request headers the instrumentation cannot decode.

    WATCH: OTel thử utf-8 rồi `unicode_escape`; byte `ff 5c 78` làm cả hai ném lỗi, và một header
    của người chưa đăng nhập thành 500 kèm cảnh báo critical.
    """

    def __init__(self, app: ASGIApp) -> None:
        # The name matters: FastAPI follows `.app` to find the instrumentation, and without it
        # adds spans of its own.
        self.app = app

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] == "http":
            headers = [(name, value) for name, value in scope["headers"] if _decodes(value)]
            scope = {**scope, "headers": headers}
        await self.app(scope, receive, send)


def _decodes(value: bytes) -> bool:
    for codec in ("utf-8", "unicode_escape"):
        try:
            value.decode(codec)
        except UnicodeDecodeError:
            continue
        return True
    return False


def instrument_client(client: httpx.AsyncClient) -> None:
    """Trace this client only.

    WATCH: không bao giờ gọi `HTTPXClientInstrumentor().instrument()`: nó bắt mọi client trong
    process, gồm cả client của sàn, và gửi `traceparent` ra ngoài.
    """
    HTTPXClientInstrumentor.instrument_client(client, request_hook=_hide_client_details)


def instrument_engine(engine: AsyncEngine) -> None:
    """One span per query, with the SQL text but never the bound values."""
    # WATCH: dùng thẳng EngineTracer: `SQLAlchemyInstrumentor().instrument(engine=...)` vá cả
    # `create_engine` toàn cục và chỉ nhận engine đầu tiên của process.
    connections = metrics.get_meter(__name__).create_up_down_counter("db.client.connections.usage")
    EngineTracer(  # type: ignore[no-untyped-call]  # the instrumentation ships without types
        trace.get_tracer(__name__), engine.sync_engine, connections
    )


def _hide_server_details(span: Span, scope: dict[str, Any]) -> None:
    # LEARN: instrumentation ghi cả query và User-Agent; attribute chỉ ghi đè được, không xoá được.
    if span.is_recording():
        path = str(scope.get("path", ""))
        span.set_attributes({"http.url": path, "http.target": path, "http.user_agent": WITHHELD})


async def _hide_client_details(span: Span, request: RequestInfo) -> None:
    if span.is_recording():
        span.set_attribute("http.url", str(httpx.URL(str(request.url)).copy_with(query=None)))
