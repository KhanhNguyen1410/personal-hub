"""Calls to the exchange are traced by hand: enough to see what failed, nothing private."""

import json
from pathlib import Path
from uuid import uuid4

import httpx
import pytest
import respx
from bybit_stub import BASE, TEST_KEY, TEST_SECRET, answer, write_credentials
from history_secrets import leaks
from opentelemetry import trace
from opentelemetry.sdk.trace.export.in_memory_span_exporter import InMemorySpanExporter
from opentelemetry.trace import StatusCode

from hub_common.correlation import request_context
from trading.adapters.bybit.client import BybitClient
from trading.domain.errors import ExchangeRejected, ExchangeUnavailable
from trading.settings import TradingSettings

POSITIONS = "/v5/position/list"


@pytest.fixture
def bybit(tmp_path: Path) -> BybitClient:
    return BybitClient(TradingSettings(), write_credentials(tmp_path))


@respx.mock
async def test_bybit_span_holds_no_key_signature_or_query(
    bybit: BybitClient, spans: InMemorySpanExporter
) -> None:
    respx.get(url__startswith=f"{BASE}{POSITIONS}").mock(return_value=answer({"list": []}))

    await bybit.get(POSITIONS, {"symbol": "BTCUSDT", "cursor": "private"}, private=True)

    (span,) = spans.get_finished_spans()
    assert span.name == f"bybit GET {POSITIONS}"
    assert dict(span.attributes or {}) == {
        "http.request.method": "GET",
        "url.path": POSITIONS,
        "http.response.status_code": 200,
        "bybit.ret_code": 0,
    }
    exported = json.dumps([json.loads(span.to_json())])
    assert leaks(exported) == []
    assert not any(value in exported for value in (TEST_KEY, TEST_SECRET, "private", "BTCUSDT"))


@respx.mock
async def test_refused_call_keeps_the_exchange_code(
    bybit: BybitClient, spans: InMemorySpanExporter
) -> None:
    respx.get(f"{BASE}{POSITIONS}").mock(return_value=answer(code=110001, msg="no order"))

    with pytest.raises(ExchangeRejected):
        await bybit.get(POSITIONS, private=True)

    (span,) = spans.get_finished_spans()
    assert (span.attributes or {})["bybit.ret_code"] == 110001


@respx.mock
async def test_unreachable_exchange_is_an_error_span_without_details(
    bybit: BybitClient, spans: InMemorySpanExporter
) -> None:
    failure = httpx.ConnectError(f"cannot reach with key {TEST_KEY}")
    respx.get(url__startswith=f"{BASE}{POSITIONS}").mock(side_effect=failure)

    with pytest.raises(ExchangeUnavailable):
        await bybit.get(POSITIONS, {"cursor": "private"}, private=True)

    (span,) = spans.get_finished_spans()
    assert span.status.status_code is StatusCode.ERROR
    assert not any(value in span.to_json() for value in (TEST_KEY, "private"))


@respx.mock
async def test_bybit_client_sends_no_traceparent_or_request_id(bybit: BybitClient) -> None:
    route = respx.get(f"{BASE}{POSITIONS}").mock(return_value=answer({"list": []}))

    with trace.get_tracer("test").start_as_current_span("request"), request_context(str(uuid4())):
        await bybit.get(POSITIONS, private=True)

    sent = route.calls.last.request.headers
    assert not {"traceparent", "baggage", "x-request-id"} & set(sent)
