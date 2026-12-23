"""Metrics: labels come from a closed set, so a client cannot create series at will."""

import socket
import threading
import urllib.request
from collections.abc import AsyncIterator
from uuid import uuid4

import pytest
from fastapi import Depends, FastAPI
from httpx import ASGITransport, AsyncClient
from prometheus_client import REGISTRY

from hub_common.auth import install_auth, require_scope
from hub_common.metrics import UNMATCHED, HttpMetricsMiddleware, start_metrics_server
from hub_common.testing.tokens import DEFAULT_ISSUER, TokenFactory
from hub_common.web import RequestIdMiddleware, install_problem_handlers

REQUESTS = "hub_http_request_duration_seconds_count"
REJECTIONS = "hub_auth_rejections_total"


@pytest.fixture
async def client(factory: TokenFactory) -> AsyncIterator[AsyncClient]:
    app = FastAPI()
    app.add_middleware(RequestIdMiddleware)
    app.add_middleware(HttpMetricsMiddleware)
    install_problem_handlers(app, {})
    install_auth(app, keys=factory.key_source(), issuer=DEFAULT_ISSUER)

    @app.get("/v1/trades/{trade_id}")
    async def trade(trade_id: str) -> str:
        return trade_id

    @app.get("/v1/secret", dependencies=[Depends(require_scope("a:read"))])
    async def secret() -> None: ...

    @app.get("/boom")
    async def boom() -> None:
        raise RuntimeError

    transport = ASGITransport(app=app, raise_app_exceptions=False)
    async with AsyncClient(transport=transport, base_url="http://test") as http:
        yield http


def requests(route: str, status: str = "200", method: str = "GET") -> float:
    labels = {"method": method, "route": route, "status": status}
    return REGISTRY.get_sample_value(REQUESTS, labels) or 0


def rejections(reason: str) -> float:
    return REGISTRY.get_sample_value(REJECTIONS, {"reason": reason}) or 0


def series() -> set[tuple[str, str, str]]:
    return {
        (s.labels["method"], s.labels["route"], s.labels["status"])
        for metric in REGISTRY.collect()
        for s in metric.samples
        if s.name == REQUESTS
    }


async def test_route_label_is_the_template_not_the_path(client: AsyncClient) -> None:
    before, trade_id = requests("/v1/trades/{trade_id}"), str(uuid4())

    await client.get(f"/v1/trades/{trade_id}")

    assert requests("/v1/trades/{trade_id}") == before + 1
    assert not any(trade_id in label for labels in series() for label in labels)


async def test_unknown_paths_share_one_label(client: AsyncClient) -> None:
    before, known = requests(UNMATCHED, "404"), series()

    for _ in range(50):
        await client.get(f"/{uuid4()}")

    assert requests(UNMATCHED, "404") == before + 50
    assert series() - known <= {("GET", UNMATCHED, "404")}


async def test_invented_methods_share_one_label(client: AsyncClient) -> None:
    known = series()

    for n in range(5):
        await client.request(f"INVENTED{n}", "/v1/trades/1")

    assert {method for method, _, _ in series() - known} <= {"other"}


async def test_unhandled_error_counts_as_500(client: AsyncClient) -> None:
    before = requests("/boom", "500")

    await client.get("/boom")

    assert requests("/boom", "500") == before + 1


async def test_401_and_403_are_counted_by_reason(
    client: AsyncClient, factory: TokenFactory
) -> None:
    before = rejections("invalid_token"), rejections("insufficient_scope")

    await client.get("/v1/secret")
    token = factory.issue(scopes=("other:read",))
    await client.get("/v1/secret", headers={"Authorization": f"Bearer {token}"})

    assert rejections("invalid_token") == before[0] + 1
    assert rejections("insufficient_scope") == before[1] + 1


async def test_no_metrics_port_opens_no_socket(monkeypatch: pytest.MonkeyPatch) -> None:
    def refuse(*_: object) -> None:
        pytest.fail("a socket was bound")

    monkeypatch.setattr(socket.socket, "bind", refuse)
    threads = threading.active_count()

    start_metrics_server(None)

    assert threading.active_count() == threads


def test_metrics_port_serves_the_registry() -> None:
    with socket.socket() as probe:
        probe.bind(("127.0.0.1", 0))
        free_port: int = probe.getsockname()[1]

    start_metrics_server(free_port)

    with urllib.request.urlopen(f"http://127.0.0.1:{free_port}/metrics", timeout=2) as answer:
        body = answer.read().decode()

    assert "hub_http_request_duration_seconds" in body
