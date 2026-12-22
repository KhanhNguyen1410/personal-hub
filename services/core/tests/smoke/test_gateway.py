"""Traefik in front of `core`, reached the way a browser reaches it."""

import os
import ssl
from collections.abc import AsyncIterator
from pathlib import Path

import httpx
import pytest

pytestmark = pytest.mark.smoke

CERT = Path("var/certs/localhost.crt")


def trusted() -> ssl.SSLContext:
    # WATCH: không tạo ở mức module: `make check` thu thập cả test smoke khi chưa có cert (CI).
    return ssl.create_default_context(cafile=CERT)


HTTPS_PORT = os.environ.get("HUB_GATEWAY_HTTPS_PORT", "8443")
HTTP_PORT = os.environ.get("HUB_GATEWAY_HTTP_PORT", "8080")
HUB_ORIGIN = f"https://localhost:{HTTPS_PORT}"
REQUEST_TIMEOUT_SECONDS = 5.0


@pytest.fixture
async def gateway() -> AsyncIterator[httpx.AsyncClient]:
    async with httpx.AsyncClient(
        base_url=HUB_ORIGIN, verify=trusted(), timeout=REQUEST_TIMEOUT_SECONDS
    ) as client:
        yield client


async def test_core_is_reachable_through_gateway_with_tls(gateway: httpx.AsyncClient) -> None:
    response = await gateway.get("/api/core/v1/does-not-exist")

    # A problem+json 404 can only come from core, Traefik's own 404 is plain text.
    assert response.status_code == 404
    assert response.headers["content-type"] == "application/problem+json"


async def test_http_redirects_to_https() -> None:
    async with httpx.AsyncClient(timeout=REQUEST_TIMEOUT_SECONDS) as client:
        response = await client.get(
            f"http://localhost:{HTTP_PORT}/api/core/v1/x", follow_redirects=False
        )

    assert response.status_code in {301, 308}
    # The redirect must land on the published HTTPS port, not the container's 443.
    assert response.headers["location"].startswith(f"https://localhost:{HTTPS_PORT}/")


@pytest.mark.parametrize(
    "path", ["/api/core/.well-known/jwks.json", "/health/ready", "/api/core/health/ready"]
)
async def test_internal_endpoints_are_not_public(gateway: httpx.AsyncClient, path: str) -> None:
    assert (await gateway.get(path)).status_code == 404


async def test_unknown_origin_gets_no_cors_headers(gateway: httpx.AsyncClient) -> None:
    response = await gateway.options(
        "/api/core/v1/auth/login",
        headers={"Origin": "https://evil.example", "Access-Control-Request-Method": "POST"},
    )

    assert "access-control-allow-origin" not in response.headers


async def test_hub_origin_gets_cors_headers(gateway: httpx.AsyncClient) -> None:
    response = await gateway.options(
        "/api/core/v1/auth/login",
        headers={"Origin": HUB_ORIGIN, "Access-Control-Request-Method": "POST"},
    )

    assert response.headers["access-control-allow-origin"] == HUB_ORIGIN
    assert response.headers["access-control-allow-credentials"] == "true"


async def test_security_headers_present_and_no_hsts(gateway: httpx.AsyncClient) -> None:
    headers = (await gateway.get("/api/core/v1/x")).headers

    assert headers["x-content-type-options"] == "nosniff"
    assert "strict-transport-security" not in headers


@pytest.mark.parametrize("path", ["/api/core/v1/auth/token", "/api/core/v1/auth/token/"])
async def test_token_endpoint_is_not_routed_by_gateway(
    gateway: httpx.AsyncClient, path: str
) -> None:
    form = {"grant_type": "client_credentials", "client_id": "x", "client_secret": "y"}

    response = await gateway.post(path, data=form)

    # Core would answer problem+json (401 invalid-client); a 404 that is not ours means no route.
    assert response.status_code == 404
    assert response.headers.get("content-type") != "application/problem+json"
