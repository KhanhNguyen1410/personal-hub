"""One in-memory span store per test process.

LEARN: OpenTelemetry cho đặt provider toàn cục đúng một lần mỗi process, và tracer nhớ provider đầu
tiên nó thấy. Vì vậy test không thay provider mà dùng chung một cái, chỉ xoá span giữa các test.
"""

from collections.abc import Iterator
from functools import cache

import pytest
from opentelemetry import trace
from opentelemetry.sdk.trace import TracerProvider
from opentelemetry.sdk.trace.export import SimpleSpanProcessor
from opentelemetry.sdk.trace.export.in_memory_span_exporter import InMemorySpanExporter


@cache
def in_memory_spans() -> InMemorySpanExporter:
    """Install the process-wide provider on the first call; always return the same store."""
    exporter = InMemorySpanExporter()
    provider = trace.get_tracer_provider()
    if not isinstance(provider, TracerProvider):
        provider = TracerProvider()
        trace.set_tracer_provider(provider)
    provider.add_span_processor(SimpleSpanProcessor(exporter))
    return exporter


@pytest.fixture
def spans() -> Iterator[InMemorySpanExporter]:
    """The finished spans of this test only: `spans.get_finished_spans()`."""
    exporter = in_memory_spans()
    exporter.clear()
    yield exporter
    exporter.clear()
