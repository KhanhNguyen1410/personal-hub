"""The smoke stack as the observability tests see it: containers, fakes and the monitoring APIs.

Everything here runs against the Compose project `personal-hub-obs` (`make obs-up`), where the
exchange and the Bot API are `bybit_server.py`. Releasing the kill switch without a human is only
allowed there, so `require_smoke_project` comes before anything that changes the stack.
"""

import asyncio
import html
import json
import os
import re
import subprocess
import time
from dataclasses import dataclass
from decimal import Decimal
from typing import Any, Final
from urllib.parse import parse_qsl, urlsplit

import httpx
import pytest
from hub_stack import HUB_ORIGIN, Hub, until

from hub_tools import obs_stack

FAKE_URL: Final = "http://127.0.0.1:18099"
GRAFANA_URL: Final = f"http://127.0.0.1:{os.environ.get('HUB_GRAFANA_PORT', '13000')}"
GRAFANA_AUTH: Final = ("admin", "obs-smoke-grafana")  # fixed by obs-smoke.yaml
TEMPORAL_UI_URL: Final = f"http://127.0.0.1:{os.environ.get('HUB_TEMPORAL_UI_PORT', '8233')}"
ALERTS_URL: Final = "http://127.0.0.1:9093/api/v2/alerts"
RUNNING_KILL: Final = 'WorkflowType="KillSwitchWorkflow" AND ExecutionStatus="Running"'
COMPOSE_TIMEOUT_SECONDS: Final = 180
WORKER_BACK_SECONDS: Final = 180
KILL_RUN_SECONDS: Final = 240  # three scans, each with five tries, when the exchange is down
OPEN_SECONDS: Final = 60
WORKER_CLI: Final = ("python", "-m", "trading.adapters.temporal.cli")
LOKI_PAGE: Final = 5000
NANOSECONDS: Final = 1_000_000_000
LINK: Final = re.compile(r'<a href="([^"]+)"')
# What Temporal and Traefik print that has the shape of a key or of a developer's path, each seen on
# the smoke stack: Temporal's own build paths and a column name, Traefik's name of a TLS curve.
VENDOR_CONSTANTS: Final = re.compile(
    r"/home/runner/(?:work/temporal|go/pkg/mod)/"
    r"|\bTemporalDatetime0\d\b"
    r"|\bSecP384r1MLKEM1024\b"
)
# Random bytes in base64: some runs of letters and digits look like a key.
SPAN_IDS: Final = frozenset({"traceId", "spanId", "parentSpanId"})


@dataclass(frozen=True, slots=True, kw_only=True)
class OpenedTrade:
    workflow_id: str
    trade: dict[str, Any]


@dataclass(frozen=True, slots=True, kw_only=True)
class AlertQuery:
    """One alert of one service, whichever label carries the service."""

    name: str
    service: str


class ObsStack:
    def __init__(self, http: httpx.AsyncClient, via: str) -> None:
        self.http = http
        self.via = via

    # --- containers ------------------------------------------------------------------------
    def require_smoke_project(self) -> None:
        """Fail unless the gateway the tests talk to belongs to the smoke project."""
        port = urlsplit(HUB_ORIGIN).port
        command = ["docker", "ps", "--filter", f"publish={port}"]
        label = '{{.Label "com.docker.compose.project"}}'
        done = subprocess.run(  # fixed argv, no shell
            [*command, "--format", label], capture_output=True, text=True, check=True
        )
        owners = done.stdout.split()
        if owners != [obs_stack.PROJECT] or obs_stack.running_containers(obs_stack.DEV_PROJECT):
            pytest.fail(f"port {port} must be served by {obs_stack.PROJECT} only, found {owners}")

    def compose(self, *args: str) -> str:
        done = subprocess.run(  # fixed argv, no shell
            obs_stack.compose_command(*args),
            env={**os.environ, **obs_stack.environment(self.via)},
            capture_output=True,
            text=True,
            check=False,
            timeout=COMPOSE_TIMEOUT_SECONDS,
        )
        if done.returncode != 0:
            pytest.fail(f"docker compose {' '.join(args)} failed:\n{done.stderr[-2000:]}")
        return done.stdout

    async def docker(self, *args: str) -> str:
        return await asyncio.to_thread(self.compose, *args)

    # --- the fakes -------------------------------------------------------------------------
    async def set_exchange(self, mode: str) -> None:
        response = await self.http.post(f"{FAKE_URL}/__mode", json={"mode": mode})
        response.raise_for_status()

    async def set_price(self, symbol: str, price: Decimal) -> None:
        body = {"symbol": symbol, "price": format(price, "f")}
        response = await self.http.post(f"{FAKE_URL}/__price", json=body)
        response.raise_for_status()

    async def last_price(self, symbol: str) -> Decimal:
        response = await self.http.get(f"{FAKE_URL}/v5/market/tickers", params={"symbol": symbol})
        return Decimal(response.json()["result"]["list"][0]["lastPrice"])

    async def assert_only_public_prices_were_asked(self) -> None:
        """No request but `GET /v5/market/*` ever left for the exchange, and none was signed."""
        calls = (await self.http.get(f"{FAKE_URL}/__calls")).json()
        assert (calls["refused"], calls["signed"]) == ([], 0)

    async def messages(self) -> list[str]:
        return list((await self.http.get(f"{FAKE_URL}/__messages")).json())

    # --- trading ---------------------------------------------------------------------------
    async def worker_cli(self, *args: str) -> str:
        done = await self.docker("exec", "-T", "trading-worker", *WORKER_CLI, *args)
        return done.strip()

    async def open_position(self, hub: Hub, symbol: str, side: str) -> OpenedTrade:
        """A hand-made signal, approved by `hub`, up to its paper position."""
        workflow_id = await self.worker_cli("force-signal", "--symbol", symbol, "--side", side)
        await hub.approve(workflow_id)
        trade = await hub.trade(workflow_id, "open", within=OPEN_SECONDS)
        return OpenedTrade(workflow_id=workflow_id, trade=trade)

    # --- alerts ----------------------------------------------------------------------------
    async def alerts(self) -> list[dict[str, Any]]:
        """What Alertmanager holds now; it publishes no port, so asked from inside."""
        raw = await self.docker("exec", "-T", "alertmanager", "wget", "-qO-", ALERTS_URL)
        return list(json.loads(raw))

    async def alert(self, query: AlertQuery, *, within: float) -> dict[str, Any]:
        async def read() -> dict[str, Any] | None:
            for alert in await self.alerts():
                labels = alert["labels"]
                service = labels.get("service") or labels.get("service_name")
                if labels["alertname"] == query.name and service == query.service:
                    found: dict[str, Any] = alert
                    return found
            return None

        return await until(read, within=within, what=f"alert {query.name} of {query.service}")

    async def message(self, *fragments: str, after: int, within: float) -> str:
        """The first Telegram message past the first `after` ones that holds every fragment."""

        async def read() -> str | None:
            new = (await self.messages())[after:]
            return next((m for m in new if all(f in m for f in fragments)), None)

        return await until(read, within=within, what=f"a message with {fragments}")

    async def sent_to_telegram(self, *, within: float) -> None:
        """Alertmanager delivered at least one notification and none failed."""

        async def read() -> bool | None:
            sent = await self.total("alertmanager_notifications_total")
            return True if sent > 0 else None

        await until(read, within=within, what="a notification sent to Telegram")
        assert await self.total("alertmanager_notifications_failed_total") == 0

    async def total(self, metric: str) -> float:
        samples = await self.prometheus(f'sum({metric}{{integration="telegram"}})')
        return float(samples[0]["value"][1]) if samples else 0.0

    # --- Grafana's data sources ------------------------------------------------------------
    async def datasource(self, uid: str, path: str, **params: str | int) -> Any:
        url = f"{GRAFANA_URL}/api/datasources/proxy/uid/{uid}{path}"
        response = await self.http.get(url, params=params, auth=GRAFANA_AUTH)
        response.raise_for_status()
        return response.json()

    async def prometheus(self, expr: str) -> list[dict[str, Any]]:
        answer = await self.datasource("prometheus", "/api/v1/query", query=expr)
        return list(answer["data"]["result"])

    async def log_lines(self, query: str, *, since_seconds: int = 3600) -> list[tuple[str, str]]:
        """Every `(service_name, line)` of the last `since_seconds`, paging back through time."""
        end = time.time_ns()
        start = end - since_seconds * NANOSECONDS
        found: list[tuple[str, str]] = []
        while True:
            answer = await self.datasource(
                "loki",
                "/loki/api/v1/query_range",
                query=query,
                start=start,
                end=end,
                limit=LOKI_PAGE,
                direction="backward",
            )
            page = [
                (int(at), stream["stream"]["service_name"], line)
                for stream in answer["data"]["result"]
                for at, line in stream["values"]
            ]
            found.extend((service, line) for _, service, line in page)
            if len(page) < LOKI_PAGE:
                return found
            end = min(at for at, _, _ in page)

    async def trace(self, trace_id: str) -> dict[str, Any]:
        answer: dict[str, Any] = await self.datasource("tempo", f"/api/traces/{trace_id}")
        return answer

    async def trace_ids(self, *, since_seconds: int = 3600, limit: int = 2000) -> list[str]:
        end = int(time.time())
        answer = await self.datasource(
            "tempo", "/api/search", start=end - since_seconds, end=end, limit=limit
        )
        return [t["traceID"] for t in answer.get("traces", [])]

    # --- state of the stack ----------------------------------------------------------------
    async def worker_up(self) -> None:
        """The worker answers Prometheus and has synced the account since now."""
        started = time.time()

        async def synced() -> bool | None:
            up = await self.prometheus('up{service="trading-worker", port="app"}')
            last = await self.prometheus(
                'hub_trading_last_sync_timestamp_seconds{service="trading-worker"}'
            )
            ready = up and up[0]["value"][1] == "1" and last
            return True if ready and float(last[0]["value"][1]) > started else None

        await until(synced, within=WORKER_BACK_SECONDS, what="trading-worker up and synced")

    async def no_kill_switch_running(self) -> None:
        async def idle() -> bool | None:
            url = f"{TEMPORAL_UI_URL}/api/v1/namespaces/hub/workflows"
            response = await self.http.get(url, params={"query": RUNNING_KILL})
            response.raise_for_status()
            return None if response.json().get("executions") else True

        await until(idle, within=KILL_RUN_SECONDS, what="the previous kill-switch run to end")


def link_of(message: str, request_id: str) -> dict[str, str]:
    """The query of the link in the block of `message` that shows `request_id`."""
    block = message[message.index(f"<code>{request_id}</code>") :]
    found = LINK.search(block)
    assert found is not None, message
    url = urlsplit(html.unescape(found.group(1)))
    assert url.path.endswith("/d/hub-request"), url.path
    return dict(parse_qsl(url.query))


def spans_of(trace: dict[str, Any]) -> list[tuple[str, str, bool]]:
    """`(service, span name, failed)` of every span in Tempo's answer."""
    spans = []
    for batch in trace.get("batches", []):
        attributes = batch["resource"]["attributes"]
        service = next(a["value"]["stringValue"] for a in attributes if a["key"] == "service.name")
        for scope in batch["scopeSpans"]:
            for span in scope["spans"]:
                failed = span.get("status", {}).get("code") in ("STATUS_CODE_ERROR", 2)
                spans.append((service, span["name"], failed))
    return spans


def without_vendor_constants(line: str) -> str:
    """`line` as the leak scan reads it."""
    return VENDOR_CONSTANTS.sub("", line)


def without_ids(node: object) -> object:
    """Tempo's answer without the random ids of its spans."""
    if isinstance(node, dict):
        return {k: without_ids(v) for k, v in node.items() if k not in SPAN_IDS}
    if isinstance(node, list):
        return [without_ids(item) for item in node]
    return node
