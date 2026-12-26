"""The real Collector, fed over the protocol of Docker's `fluentd` driver and over OTLP."""

import json
import socket
import struct
import subprocess
import time
from collections.abc import Iterator
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Final

import httpx
import pytest
import yaml

pytestmark = pytest.mark.integration

ROOT: Final = Path(__file__).parents[4]
COLLECTOR: Final = ROOT / "deploy" / "monitoring" / "collector.yaml"
OVERLAY: Final = ROOT / "deploy" / "compose" / "observability.yaml"
WAIT_SECONDS: Final = 30
SERVICES: Final = ("trading", "trading-worker", "core")
ROUNDS: Final = 200
# Laid over the real file: the same receiver and processors, written to a file instead of Loki.
TO_A_FILE: Final = """
exporters:
  file:
    path: /out/logs.json
  file/traces:
    path: /out/traces.json
service:
  pipelines:
    logs:
      exporters: [file]
    traces:
      exporters: [file/traces]
"""


@dataclass(frozen=True, slots=True, kw_only=True)
class Running:
    logs_port: int
    otlp: str
    out: Path


def pack_string(text: str) -> bytes:
    data = text.encode()
    return b"\xda" + struct.pack(">H", len(data)) + data


def forward_message(tag: str, line: str) -> bytes:
    """One `[tag, time, record]` event in MessagePack, as the `fluentd` driver sends it."""
    record = b"\x81" + pack_string("log") + pack_string(line)
    return b"\x93" + pack_string(tag) + b"\xce" + struct.pack(">I", int(time.time())) + record


def docker(*args: str) -> str:
    done = subprocess.run(  # fixed argv, no shell
        ["docker", *args], capture_output=True, text=True, check=False, timeout=WAIT_SECONDS
    )
    # `check=True` would hide the reason, and in CI the log is all there is.
    assert done.returncode == 0, f"docker {args[0]} failed: {done.stderr.strip()}"
    return done.stdout.strip()


@pytest.fixture
def collector(tmp_path: Path) -> Iterator[Running]:
    image = yaml.safe_load(OVERLAY.read_text("utf-8"))["services"]["otel-collector"]["image"]
    out = tmp_path / "out"
    out.mkdir()
    out.chmod(0o777)  # the image runs as its own user
    (out / "to-file.yaml").write_text(TO_A_FILE, "utf-8")
    container = docker(
        *("run", "-d", "-v", f"{out}:/out", "-p", "127.0.0.1::24224"),
        *("-p", "127.0.0.1::13133", "-p", "127.0.0.1::4318"),
        *("-v", f"{COLLECTOR}:/etc/collector.yaml:ro", image),
        *("--config=/etc/collector.yaml", "--config=/out/to-file.yaml"),
    )
    try:
        health = f"http://{docker('port', container, '13133')}"
        wait_until(lambda: answers(health))
        yield Running(
            logs_port=int(docker("port", container, "24224").rsplit(":", 1)[1]),
            otlp=f"http://{docker('port', container, '4318')}",
            out=out,
        )
    finally:
        subprocess.run(["docker", "rm", "-f", container], capture_output=True, check=False)


def answers(url: str) -> bool:
    try:
        return httpx.get(url, timeout=1).is_success
    except httpx.TransportError:
        return False


def wait_until(condition: Any) -> None:
    deadline = time.monotonic() + WAIT_SECONDS
    while time.monotonic() < deadline:
        if condition():
            return
        time.sleep(0.2)
    pytest.fail("the Collector did not get there in time")


def stored(path: Path) -> list[tuple[str | None, str]]:
    """(service_name, line) of every record the Collector wrote."""
    if not path.exists():
        return []
    found: list[tuple[str | None, str]] = []
    complete = path.read_text("utf-8").split("\n")[:-1]  # the last one may be half written
    for line in complete:
        for resource in json.loads(line)["resourceLogs"]:
            attributes = {
                a["key"]: a["value"].get("stringValue", "")
                for a in resource.get("resource", {}).get("attributes", [])
            }
            for scope in resource["scopeLogs"]:
                name = attributes.get("service.name")
                found.extend((name, r["body"]["stringValue"]) for r in scope["logRecords"])
    return found


def test_every_line_keeps_the_name_of_its_own_service(collector: Running) -> None:
    path = collector.out / "logs.json"
    # Sent in one write, so that the receiver batches lines of several containers together.
    payload = b"".join(
        forward_message(service, service) for _ in range(ROUNDS) for service in SERVICES
    )

    address = ("127.0.0.1", collector.logs_port)
    with socket.create_connection(address, timeout=WAIT_SECONDS) as connection:
        connection.sendall(payload)
        wait_until(lambda: len(stored(path)) >= ROUNDS * len(SERVICES))

    assert [(name, line) for name, line in stored(path) if name != line] == []


def failed_span() -> dict[str, Any]:
    error = "not null violation\nDETAIL:  Failing row contains (7, $argon2id$abc).\n[SQL: INSERT]"
    attributes = [
        {"key": key, "value": {"stringValue": error}}
        for key in ("exception.message", "exception.stacktrace")
    ]
    now = str(time.time_ns())
    span = {
        "traceId": "0af7651916cd43dd8448eb211c80319c",
        "spanId": "b7ad6b7169203331",
        "name": "RunActivity:save",
        "startTimeUnixNano": now,
        "endTimeUnixNano": now,
        "status": {"code": 2, "message": error},
        "events": [{"name": "exception", "timeUnixNano": now, "attributes": attributes}],
    }
    return {"resourceSpans": [{"scopeSpans": [{"spans": [span]}]}]}


def test_a_stored_span_holds_no_row_values(collector: Running) -> None:
    path = collector.out / "traces.json"

    httpx.post(f"{collector.otlp}/v1/traces", json=failed_span(), timeout=5).raise_for_status()
    wait_until(lambda: path.exists() and path.read_text("utf-8").endswith("\n"))

    written = path.read_text("utf-8")
    assert "argon2id" not in written
    assert written.count("not null violation") == 3
    assert written.count("[SQL: INSERT]") == 3
