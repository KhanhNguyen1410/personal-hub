"""The real Traefik with the files of staging (and of dev), before a stand-in for the services."""

import http.client
import json
import ssl
import subprocess
import time
import uuid
from collections.abc import Iterator, Mapping
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Final
from urllib.parse import unquote

import pytest
import yaml

import hub_deploy
from hub_tools.staging_config import staging_config

pytestmark = pytest.mark.integration

ROOT: Final = Path(__file__).parents[4]
TRAEFIK: Final = ROOT / "deploy" / "traefik"
PYTHON: Final = (
    "python:3.12-slim@sha256:df5f432ededef71dda688441d1e57f631b2427541ac6cce5cf65da41745d3f76"
)
ORIGIN: Final = hub_deploy.Config().origin
HOST: Final = ORIGIN.removeprefix("https://")
DEV_ORIGIN: Final = "https://localhost:8443"
TOKEN: Final = "/api/core/v1/auth/token"
START_SECONDS: Final = 20
CORE_PORT: Final = 8000
# Answers on the port of the API services and on the one of the static sites, and says what it got.
BACKEND: Final = """\
import json, threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer


class Handler(BaseHTTPRequestHandler):
    def do_GET(self):
        body = json.dumps({"port": self.server.server_port, "path": self.path,
                           "for": self.headers.get("X-Forwarded-For")}).encode()
        self.send_response(200)
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    do_POST = do_GET


threading.Thread(target=ThreadingHTTPServer(("", 80), Handler).serve_forever).start()
ThreadingHTTPServer(("", 8000), Handler).serve_forever()
"""


def docker(*args: str) -> str:
    result = subprocess.run(
        ["docker", *args], capture_output=True, text=True, check=False, timeout=120
    )
    assert result.returncode == 0, result.stderr
    return result.stdout.strip()


@dataclass(frozen=True, slots=True, kw_only=True)
class Answer:
    status: int
    headers: Mapping[str, str]
    body: bytes

    @property
    def seen(self) -> dict[str, Any]:
        """What the service behind the gateway got; empty when none was reached."""
        try:
            found: dict[str, Any] = json.loads(self.body)
        except ValueError:
            return {}
        return found


@dataclass(frozen=True, slots=True, kw_only=True)
class Gateway:
    host: str
    https: int
    http: int

    def ask(
        self,
        path: str,
        *,
        host: str = "",
        tls: bool = True,
        headers: Mapping[str, str] | None = None,
    ) -> Answer:
        """Send `path` exactly as it is; a normal client would tidy it up first."""
        connection: http.client.HTTPConnection
        if tls:
            context = ssl.create_default_context()
            context.check_hostname = False
            context.verify_mode = ssl.CERT_NONE
            connection = http.client.HTTPSConnection(
                "127.0.0.1", self.https, timeout=10, context=context
            )
        else:
            connection = http.client.HTTPConnection("127.0.0.1", self.http, timeout=10)
        try:
            connection.request("GET", path, headers={"Host": host or self.host, **(headers or {})})
            response = connection.getresponse()
            found = {name.lower(): value for name, value in response.getheaders()}
            return Answer(status=response.status, headers=found, body=response.read())
        finally:
            connection.close()


@pytest.fixture(scope="module")
def network() -> Iterator[str]:
    name = f"hub-gateway-test-{uuid.uuid4().hex[:8]}"
    docker("network", "create", name)
    upstreams = ("core", "learning", "trading", "ops", "web")
    aliases = [f"--network-alias={alias}" for alias in upstreams]
    backend = docker(
        *("run", "--detach", "--rm", "--network", name, "--network-alias=landing", *aliases),
        *(PYTHON, "python", "-c", BACKEND),
    )
    yield name
    docker("rm", "--force", backend)
    docker("network", "rm", name)


def run_gateway(network: str, service: Mapping[str, Any], origin: str) -> Iterator[Gateway]:
    # No certificate resolver: a test must not ask Let's Encrypt for anything.
    env = {**service.get("environment", {}), "HUB_GATEWAY_CERT_RESOLVER": ""}
    env["HUB_CORE_PUBLIC_ORIGIN"] = origin
    container = docker(
        *("run", "--detach", "--network", network),
        *("--publish", "127.0.0.1::443", "--publish", "127.0.0.1::80"),
        *(part for name, value in env.items() for part in ("--env", f"{name}={value}")),
        *("--volume", f"{TRAEFIK}:/etc/traefik/config:ro", "--tmpfs", "/acme"),
        *(service["image"], *service["command"]),
    )
    try:
        ports = [
            int(docker("port", container, port).splitlines()[0].rsplit(":", 1)[1])
            for port in ("443/tcp", "80/tcp")
        ]
        gateway = Gateway(host=origin.removeprefix("https://"), https=ports[0], http=ports[1])
        wait_until_routed(gateway, container)
        yield gateway
    finally:
        docker("rm", "--force", container)


def wait_until_routed(gateway: Gateway, container: str) -> None:
    deadline = time.monotonic() + START_SECONDS
    while True:
        try:
            if gateway.ask("/").seen:
                return
        except OSError:
            pass
        if time.monotonic() > deadline:
            log = subprocess.run(
                ["docker", "logs", container], capture_output=True, text=True, check=False
            )
            pytest.fail(f"the gateway routes nothing: {log.stdout[-2000:]}{log.stderr[-2000:]}")
        time.sleep(0.2)


@pytest.fixture(scope="module")
def staging(network: str) -> Iterator[Gateway]:
    yield from run_gateway(network, staging_config()["services"]["gateway"], ORIGIN)


@pytest.fixture(scope="module")
def dev(network: str) -> Iterator[Gateway]:
    text = (ROOT / "deploy/compose/compose.yaml").read_text(encoding="utf-8")
    service = {k: v for k, v in yaml.safe_load(text)["services"]["gateway"].items()}
    yield from run_gateway(network, service, DEV_ORIGIN)


PATH_TRICKS: Final = (
    TOKEN,
    f"{TOKEN}/",
    f"{TOKEN}?x=1",
    f"{TOKEN};x=1",
    f"/{TOKEN}",
    "/api/core/v1/auth//token",
    "/api/core//v1/auth/token",
    "/api//core/v1/auth/token",
    "/api/core/v1/auth/./token",
    "/api/core/v1/auth/x/../token",
    "/api/core/v1/auth/..;/auth/token",
    "/api/core/v1/x/../auth/token",
    "/api/core/v1/auth%2Ftoken",
    "/api/core/v1/auth%2ftoken",
    "/api/core/v1%2Fauth%2Ftoken",
    "/api/core/v1/auth/%74oken",
    "/api/core/v1/auth/%2e/token",
    "/api/core/v1/auth/x/%2e%2e/token",
    "/api/core/v1/auth/x%2F..%2Ftoken",
    "/api/core/v1/auth/%2574oken",
    "/api/core/v1/auth\\token",
    "/api/core/v1/auth/%5Ctoken",
    "/api/core/v1/auth/TOKEN",
    "/API/core/v1/auth/token",
    "/api/learning/../core/v1/auth/token",
    "/api/learning/v1/../../core/v1/auth/token",
)


@pytest.mark.parametrize("path", PATH_TRICKS)
@pytest.mark.parametrize("environment", ["staging", "dev"])
def test_internal_token_route_cannot_be_reached_by_path_tricks(
    request: pytest.FixtureRequest, environment: str, path: str
) -> None:
    gateway: Gateway = request.getfixturevalue(environment)

    seen = gateway.ask(path).seen

    # `core` compares the decoded path, case and slashes included; a slash at the end redirects.
    if seen.get("port") == CORE_PORT:
        assert unquote(seen["path"].split("?")[0]).rstrip("/") != "/v1/auth/token"


@pytest.mark.parametrize("environment", ["staging", "dev"])
def test_an_encoded_slash_is_refused(request: pytest.FixtureRequest, environment: str) -> None:
    gateway: Gateway = request.getfixturevalue(environment)

    # Traefik compares the path as sent, `core` the decoded one: the gateway must not pass it on.
    assert gateway.ask("/api/core/v1/auth%2Ftoken").status == 400


def test_an_uploaded_file_may_have_any_name(staging: Gateway) -> None:
    query = "name=a%2Fb%5C100%25%3B%23%3F.pdf"

    assert staging.ask(f"/api/learning/v1/documents?{query}").seen["path"].endswith(query)


def test_core_is_reached_when_the_path_is_allowed(staging: Gateway) -> None:
    seen = staging.ask("/api/core/v1/auth/login").seen

    assert (seen["port"], seen["path"]) == (CORE_PORT, "/v1/auth/login")


@pytest.mark.parametrize(
    "path",
    ["/", "/hub/", "/api/core/v1/registry", "/api/trading/v1/trades", "/api/ops/v1/health"],
)
@pytest.mark.parametrize(
    "host", ["other.example", "127.0.0.1", f"x.{HOST}", f"{HOST}.evil.example"]
)
def test_unknown_host_gets_no_route(staging: Gateway, host: str, path: str) -> None:
    answer = staging.ask(path, host=host)

    assert (answer.status, answer.seen) == (404, {})


def test_every_checked_path_has_a_route(staging: Gateway) -> None:
    rules = hub_deploy.Rules.parse((ROOT / "deploy/staging.json").read_text(encoding="utf-8"))

    assert [path for path, _ in rules.health if not staging.ask(path).seen] == []


@pytest.mark.parametrize("path", ["/", "/hub/", "/api/core/v1/registry", "/api/learning/v1/tasks"])
def test_staging_asks_for_https_and_stays_out_of_search_engines(
    staging: Gateway, path: str
) -> None:
    headers = staging.ask(path).headers

    # This host only: other names of the domain may not have HTTPS.
    assert headers["strict-transport-security"] == "max-age=86400"
    assert headers["x-robots-tag"] == "noindex, nofollow"
    assert headers["x-content-type-options"] == "nosniff"
    assert "content-security-policy" in headers


def test_http_moves_to_https_on_the_normal_port(staging: Gateway) -> None:
    answer = staging.ask("/hub/", tls=False)

    assert answer.status in {301, 308}
    assert answer.headers["location"] == f"{ORIGIN}/hub/"


def test_a_client_cannot_choose_its_own_address(staging: Gateway) -> None:
    seen = staging.ask("/api/core/v1/registry", headers={"X-Forwarded-For": "203.0.113.9"}).seen

    assert "203.0.113.9" not in seen["for"]


def test_staging_allows_only_its_own_origin(staging: Gateway) -> None:
    path = "/api/core/v1/registry"

    assert (
        staging.ask(path, headers={"Origin": ORIGIN}).headers["access-control-allow-origin"]
        == ORIGIN
    )
    assert (
        "access-control-allow-origin"
        not in staging.ask(path, headers={"Origin": DEV_ORIGIN}).headers
    )


def test_dev_cors_origin_is_unchanged(dev: Gateway) -> None:
    path = "/api/core/v1/registry"
    answer = dev.ask(path, headers={"Origin": DEV_ORIGIN})

    assert answer.headers["access-control-allow-origin"] == DEV_ORIGIN
    assert (
        "access-control-allow-origin"
        not in dev.ask(path, headers={"Origin": "https://evil.example"}).headers
    )
    # HSTS on localhost would force HTTPS on every other project of this machine.
    assert "strict-transport-security" not in answer.headers


def dynamic(folder: str, name: str) -> dict[str, Any]:
    text = (TRAEFIK / folder / name).read_text(encoding="utf-8")
    found: dict[str, Any] = yaml.safe_load(text)["http"]
    return found


def test_staging_routes_are_the_dev_routes_behind_the_domain() -> None:
    """Two copies on purpose, so dev cannot break staging; this keeps them the same."""
    dev_routes = dynamic("dynamic", "routes.yaml")
    routes = dynamic("dynamic-staging", "routes.yaml")

    assert routes["services"] == dev_routes["services"]
    assert routes["routers"].keys() == dev_routes["routers"].keys()
    for name, router in routes["routers"].items():
        original = dev_routes["routers"][name]
        host, _, rest = router["rule"].partition(" && ")
        assert host.startswith("Host(`"), name
        assert rest == original["rule"], name
        assert router["middlewares"] == [*original["middlewares"], "staging-headers"], name
        same = ("entryPoints", "priority", "service")
        assert {k: router[k] for k in same} == {k: original[k] for k in same}, name


def test_staging_middlewares_are_the_dev_ones_plus_its_headers() -> None:
    extra = dynamic("dynamic-staging", "middlewares.yaml")["middlewares"]
    extra.pop("staging-headers")

    assert extra == dynamic("dynamic", "middlewares.yaml")["middlewares"]
