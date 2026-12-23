"""Traces: one per request across HTTP and Temporal, no private data, never in the way."""

import json
import logging
import socket
import subprocess
import sys
import time
from collections.abc import AsyncIterator, Sequence
from uuid import uuid4

import pytest
import respx
import structlog
from fastapi import FastAPI
from httpx import ASGITransport, AsyncClient
from opentelemetry import trace
from opentelemetry.sdk.trace import ReadableSpan
from opentelemetry.sdk.trace.export.in_memory_span_exporter import InMemorySpanExporter
from opentelemetry.trace import SpanKind

from hub_common.log import configure_logging
from hub_common.otel import ObservabilitySettings, configure_tracing, instrument_app
from hub_common.web import RequestIdMiddleware, install_problem_handlers
from hub_common.web.http_client import internal_client

CORE = "http://core:8000"


def build_app() -> FastAPI:
    app = FastAPI()
    app.add_middleware(RequestIdMiddleware)
    install_problem_handlers(app, {})

    @app.get("/things/{thing_id}")
    async def thing(thing_id: str) -> dict[str, str]:
        return {"id": thing_id}

    @app.get("/health/live")
    async def live() -> dict[str, str]:
        return {"status": "ok"}

    @app.get("/calls-core")
    async def calls_core() -> None:
        async with internal_client(base_url=CORE) as http:
            await http.get("/v1/me", params={"cursor": "private-cursor"})

    @app.get("/boom")
    async def boom() -> None:
        raise RuntimeError

    instrument_app(app)
    return app


@pytest.fixture
async def client() -> AsyncIterator[AsyncClient]:
    transport = ASGITransport(app=build_app(), raise_app_exceptions=False)
    async with AsyncClient(transport=transport, base_url="http://test") as http:
        yield http


def of_kind(spans: Sequence[ReadableSpan], kind: SpanKind) -> list[ReadableSpan]:
    return [span for span in spans if span.kind is kind]


async def test_server_span_carries_the_request_id(
    client: AsyncClient, spans: InMemorySpanExporter
) -> None:
    request_id = str(uuid4())

    await client.get("/things/7", headers={"X-Request-Id": request_id})

    (server,) = spans.get_finished_spans()
    assert server.name == "GET /things/{thing_id}"
    assert server.attributes is not None
    assert server.attributes["hub.request_id"] == request_id


async def test_health_probe_makes_no_span(client: AsyncClient, spans: InMemorySpanExporter) -> None:
    await client.get("/health/live")

    assert spans.get_finished_spans() == ()


@respx.mock
async def test_internal_call_joins_the_trace_of_its_request(
    client: AsyncClient, spans: InMemorySpanExporter
) -> None:
    route = respx.get(url__startswith=f"{CORE}/v1/me")

    await client.get("/calls-core")

    (server,) = of_kind(spans.get_finished_spans(), SpanKind.SERVER)
    (outgoing,) = of_kind(spans.get_finished_spans(), SpanKind.CLIENT)
    assert outgoing.context.trace_id == server.context.trace_id
    sent = route.calls.last.request.headers["traceparent"]
    assert format(server.context.trace_id, "032x") in sent


@respx.mock
async def test_spans_hold_no_query_and_no_header(
    client: AsyncClient, spans: InMemorySpanExporter
) -> None:
    respx.get(url__startswith=f"{CORE}/v1/me")
    headers = {"Authorization": "Bearer private-token", "User-Agent": "private-agent"}

    await client.get("/calls-core", params={"q": "private-query"}, headers=headers)

    exported = "".join(span.to_json() for span in spans.get_finished_spans())
    assert "/v1/me" in exported
    assert "private-" not in exported


async def test_unhandled_error_is_logged_with_the_id_of_its_trace(
    client: AsyncClient, spans: InMemorySpanExporter, capsys: pytest.CaptureFixture[str]
) -> None:
    configure_logging()

    await client.get("/boom")

    (line,) = [line for line in capsys.readouterr().out.splitlines() if "unhandled_error" in line]
    (server,) = spans.get_finished_spans()
    entry = json.loads(line)
    assert entry["trace_id"] == format(server.context.trace_id, "032x")
    assert entry["request_id"]


@pytest.mark.usefixtures("spans")
def test_log_line_inside_a_span_has_trace_and_span_id(capsys: pytest.CaptureFixture[str]) -> None:
    configure_logging()

    with trace.get_tracer("test").start_as_current_span("work") as span:
        structlog.get_logger().info("inside")
    structlog.get_logger().info("outside")

    inside, outside = (json.loads(line) for line in capsys.readouterr().out.splitlines())
    context = span.get_span_context()
    assert inside["trace_id"] == format(context.trace_id, "032x")
    assert inside["span_id"] == format(context.span_id, "016x")
    assert "trace_id" not in outside


def closed_port() -> int:
    with socket.socket() as listener:
        listener.bind(("127.0.0.1", 0))
        port: int = listener.getsockname()[1]
        return port


async def test_unreachable_collector_neither_slows_nor_fails_a_request(client: AsyncClient) -> None:
    endpoint = f"http://127.0.0.1:{closed_port()}/v1/traces"
    shutdown = configure_tracing(ObservabilitySettings(traces_endpoint=endpoint))

    started = time.perf_counter()
    statuses = {(await client.get(f"/things/{n}")).status_code for n in range(20)}
    served = time.perf_counter() - started
    started = time.perf_counter()
    shutdown()
    stopped = time.perf_counter() - started

    assert statuses == {200}
    assert served < 1
    assert stopped < 3


def test_silent_collector_cannot_hold_up_shutdown() -> None:
    """The worst case: the connection opens, then nothing ever answers."""
    with socket.socket() as listener:
        listener.bind(("127.0.0.1", 0))
        listener.listen()
        endpoint = f"http://127.0.0.1:{listener.getsockname()[1]}/v1/traces"
        shutdown = configure_tracing(ObservabilitySettings(traces_endpoint=endpoint))
        with trace.get_tracer("test").start_as_current_span("work"):
            pass

        started = time.perf_counter()
        shutdown()

    assert time.perf_counter() - started < 3


def test_failed_export_is_a_warning_not_an_error(capsys: pytest.CaptureFixture[str]) -> None:
    """A dead Collector has its own alert; an error line here would raise a second one."""
    configure_logging()

    logging.getLogger("opentelemetry.exporter.otlp").error("Failed to export span batch")

    assert json.loads(capsys.readouterr().out)["level"] == "warning"


def test_no_endpoint_still_makes_real_spans() -> None:
    """Without them `request_id` could not cross a workflow (`TracingInterceptor`)."""
    configure_tracing(ObservabilitySettings())()

    with trace.get_tracer("test").start_as_current_span("work") as span:
        assert span.get_span_context().is_valid


@pytest.mark.usefixtures("spans")
async def test_a_header_no_codec_reads_does_not_break_the_request(client: AsyncClient) -> None:
    # The instrumentation decodes headers as UTF-8, then as `unicode_escape`; both fail on this.
    response = await client.get("/things/7", headers={b"User-Agent": b"\xff\\x"})

    assert response.status_code == 200
    assert response.headers["X-Request-Id"]


UNSAMPLED_PARENT = """
from opentelemetry import trace
from opentelemetry.trace import NonRecordingSpan, SpanContext, TraceFlags
from hub_common.otel import ObservabilitySettings, configure_tracing

configure_tracing(ObservabilitySettings(service_name="test"))
parent = SpanContext(trace_id=1, span_id=2, is_remote=True, trace_flags=TraceFlags(0))
context = trace.set_span_in_context(NonRecordingSpan(parent))
print(trace.get_tracer("t").start_span("s", context=context).is_recording())
"""


def test_a_caller_cannot_switch_tracing_off() -> None:
    finished = subprocess.run(
        [sys.executable, "-c", UNSAMPLED_PARENT],
        capture_output=True,
        text=True,
        timeout=30,
        check=True,
    )

    assert finished.stdout.strip() == "True"
