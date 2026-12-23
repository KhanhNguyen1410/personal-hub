"""Every query is a span; its bound values never are."""

from collections.abc import Callable

import pytest
from opentelemetry import trace
from opentelemetry.sdk.trace.export.in_memory_span_exporter import InMemorySpanExporter
from sqlalchemy import text
from sqlalchemy.exc import DBAPIError
from sqlalchemy.ext.asyncio import AsyncEngine

from hub_common.otel import instrument_engine

pytestmark = pytest.mark.integration


async def test_query_span_joins_the_trace_and_hides_bound_values(
    connect_as: Callable[[str], AsyncEngine], spans: InMemorySpanExporter
) -> None:
    engine = connect_as("core")
    instrument_engine(engine)

    with trace.get_tracer("test").start_as_current_span("request") as request:
        async with engine.connect() as conn:
            await conn.execute(text("SELECT CAST(:v AS text)"), {"v": "private-value"})
            with pytest.raises(DBAPIError):
                await conn.execute(text("SELECT CAST(:v AS text) FROM nowhere"), {"v": "private-x"})

    finished = [span for span in spans.get_finished_spans() if span.name.startswith("SELECT")]
    trace_id = request.get_span_context().trace_id
    assert [span.context.trace_id for span in finished] == [trace_id, trace_id]
    assert [span.status.is_ok for span in finished] == [True, False]
    assert "private-" not in "".join(span.to_json() for span in finished)
