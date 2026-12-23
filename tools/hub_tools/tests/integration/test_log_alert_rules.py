"""The log alerts, evaluated by a real Loki over lines like the ones our services write."""

import json
import subprocess
import time
from collections.abc import Iterator
from pathlib import Path
from typing import Any, Final

import httpx
import pytest
import yaml

pytestmark = pytest.mark.integration

ROOT: Final = Path(__file__).parents[4]
LOKI_DIR: Final = ROOT / "deploy" / "monitoring" / "loki"
OVERLAY: Final = ROOT / "deploy" / "compose" / "observability.yaml"
READY_SECONDS: Final = 60
DOCKER_RUN: Final = (
    *("docker", "run", "-d", "--rm", "-p", "127.0.0.1::3100"),
    *("--tmpfs", "/loki:mode=1777"),
)
NANOSECONDS: Final = 1_000_000_000
REQUEST: Final = "11111111-1111-4111-8111-111111111111"
TRACE: Final = "0af7651916cd43dd8448eb211c80319c"

LINES: Final = {
    "trading-worker": [
        json.dumps(
            {
                "event": "activity_failed",
                "level": "error",
                "activity": "sync_account",
                "request_id": REQUEST,
                "trace_id": TRACE,
                "error": "ExchangeUnavailable: down",
            }
        ),
        json.dumps({"event": "activity_attempt_failed", "level": "warning", "request_id": REQUEST}),
    ],
    "trading": [
        json.dumps({"event": "ok", "level": "info", "request_id": REQUEST}),
        json.dumps({"event": "process_crashed", "level": "critical"}),
    ],
    # Temporal logs these at every start; its lines have `msg`, ours always have `event`.
    "temporal": [json.dumps({"level": "error", "msg": "error fetching user data from parent"})],
    "postgres": ["2026-12-23 LOG:  level=error is only text here"],
    "gateway": [json.dumps({"RequestPath": "/x", "DownstreamStatus": 500})],
}


@pytest.fixture(scope="module")
def loki() -> Iterator[httpx.Client]:
    image = yaml.safe_load(OVERLAY.read_text(encoding="utf-8"))["services"]["loki"]["image"]
    container = subprocess.run(  # fixed argv, no shell
        [*DOCKER_RUN, "-v", f"{LOKI_DIR}:/etc/loki:ro", image, "-config.file=/etc/loki/loki.yaml"],
        capture_output=True,
        text=True,
        check=True,
        timeout=READY_SECONDS,
    ).stdout.strip()
    try:
        port = subprocess.run(
            ["docker", "port", container, "3100"], capture_output=True, text=True, check=True
        ).stdout.strip()
        with httpx.Client(base_url=f"http://{port}", timeout=5) as client:
            wait_until_ready(client)
            push(client)
            yield client
    finally:
        subprocess.run(["docker", "stop", "-t", "2", container], capture_output=True, check=False)


def wait_until_ready(client: httpx.Client) -> None:
    deadline = time.monotonic() + READY_SECONDS
    while time.monotonic() < deadline:
        try:
            if client.get("/ready").is_success:
                return
        except httpx.TransportError:
            pass
        time.sleep(0.5)
    pytest.fail("Loki did not become ready")


def push(client: httpx.Client) -> None:
    now = time.time_ns() - NANOSECONDS
    streams = [
        {
            "stream": {"service_name": service},
            "values": [[str(now + n), line] for n, line in enumerate(lines)],
        }
        for service, lines in LINES.items()
    ]
    client.post("/loki/api/v1/push", json={"streams": streams}).raise_for_status()


def firing(client: httpx.Client, alert: str) -> list[dict[str, str]]:
    groups = yaml.safe_load((LOKI_DIR / "rules/fake/errors.yaml").read_text("utf-8"))["groups"]
    expr = next(r["expr"] for g in groups for r in g["rules"] if r["alert"] == alert)
    answer = client.get("/loki/api/v1/query", params={"query": expr})
    assert answer.is_success, answer.text
    return [series["metric"] for series in answer.json()["data"]["result"]]


def test_a_failed_activity_fires_with_everything_the_link_needs(loki: httpx.Client) -> None:
    assert firing(loki, "ErrorWithRequestId") == [
        {
            "service_name": "trading-worker",
            "event": "activity_failed",
            "activity": "sync_account",
            "request_id": REQUEST,
            "trace_id": TRACE,
        }
    ]


def test_a_crash_without_a_request_fires_the_other_alert(loki: httpx.Client) -> None:
    assert firing(loki, "ErrorWithoutRequestId") == [
        {"service_name": "trading", "event": "process_crashed"}
    ]


def test_the_ruler_loaded_both_alerts(loki: httpx.Client) -> None:
    answer: dict[str, Any] = loki.get("/prometheus/api/v1/rules").json()

    rules = [rule for group in answer["data"]["groups"] for rule in group["rules"]]
    assert {rule["name"] for rule in rules} == {"ErrorWithRequestId", "ErrorWithoutRequestId"}
    assert [rule["lastError"] for rule in rules if rule.get("lastError")] == []
