"""One request id per piece of work, bound and undone everywhere at once."""

import json
from uuid import uuid4

import httpx
import pytest
import respx
import structlog
from httpx import AsyncClient
from opentelemetry import baggage, context, propagate

from hub_common.correlation import (
    BAGGAGE_KEY,
    install_propagation,
    request_context,
    request_id_from_baggage,
    request_id_var,
)
from hub_common.log import configure_logging
from hub_common.web.http_client import internal_client

CORE = "http://core:8000"


def bound_everywhere() -> tuple[object, object, object]:
    logged = structlog.contextvars.get_contextvars().get("request_id")
    return request_id_var.get(), logged, request_id_from_baggage()


def test_request_context_binds_the_id_everywhere() -> None:
    request_id = str(uuid4())

    with request_context(request_id):
        bound = bound_everywhere()

    assert bound == (request_id, request_id, request_id)


def test_request_context_restores_the_previous_id() -> None:
    outer, inner = str(uuid4()), str(uuid4())

    with request_context(outer):
        with pytest.raises(LookupError), request_context(inner):
            raise LookupError
        after_inner = bound_everywhere()

    assert after_inner == (outer, outer, outer)
    assert bound_everywhere() == (None, None, None)


@pytest.mark.parametrize("bad", ["x\nFAKE", "abc", "", "z" * 36, 7])
def test_baggage_with_a_malformed_id_is_ignored(bad: object) -> None:
    token = context.attach(baggage.set_baggage(BAGGAGE_KEY, bad))
    try:
        assert request_id_from_baggage() is None
    finally:
        context.detach(token)


@respx.mock
async def test_internal_client_forwards_the_bound_request_id() -> None:
    route = respx.get(f"{CORE}/x")
    request_id = str(uuid4())

    async with internal_client(base_url=CORE) as http:
        with request_context(request_id):
            await http.get("/x")

    assert route.calls.last.request.headers["X-Request-Id"] == request_id


@respx.mock
async def test_internal_client_sends_no_header_outside_a_request() -> None:
    route = respx.get(f"{CORE}/x")

    async with internal_client(base_url=CORE) as http:
        await http.get("/x")

    assert "X-Request-Id" not in route.calls.last.request.headers


@respx.mock
async def test_internal_client_keeps_the_callers_own_hooks() -> None:
    respx.get(f"{CORE}/x")
    seen: list[str] = []

    async def hook(request: httpx.Request) -> None:
        seen.append(request.url.path)

    async with internal_client(base_url=CORE, event_hooks={"request": [hook]}) as http:
        await http.get("/x")

    assert seen == ["/x"]


async def test_client_baggage_header_cannot_change_the_request_id(client: AsyncClient) -> None:
    install_propagation()
    foreign = str(uuid4())

    response = await client.get("/baggage", headers={"baggage": f"request_id={foreign}"})

    returned = response.headers["X-Request-Id"]
    assert returned != foreign
    assert json.loads(response.text) == {"request_id": returned}


def test_configure_logging_stops_baggage_from_reaching_http_headers() -> None:
    configure_logging()
    headers: dict[str, str] = {}

    with request_context(str(uuid4())):
        propagate.inject(headers)

    assert "baggage" not in headers
