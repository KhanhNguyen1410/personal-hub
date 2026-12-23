"""Each tool checks its own configuration, in the same image the stack runs."""

import json
import re
import shutil
import subprocess
from dataclasses import dataclass
from pathlib import Path
from typing import Final

import pytest
import yaml

pytestmark = pytest.mark.integration

ROOT: Final = Path(__file__).parents[4]
MONITORING: Final = ROOT / "deploy" / "monitoring"
OVERLAY: Final = ROOT / "deploy" / "compose" / "observability.yaml"
TIMEOUT_SECONDS: Final = 60
DOCKER_RUN: Final = ("docker", "run", "--rm", "--network", "none")


@dataclass(frozen=True, slots=True, kw_only=True)
class Check:
    service: str
    file: str
    mount: str = "."  # which part of deploy/monitoring the container sees...
    at: str = "/config"  # ...and where: rule files and templates have absolute paths
    entrypoint: str | None = None
    args: tuple[str, ...]


CHECKS: Final = (
    Check(
        service="prometheus",
        file="prometheus/prometheus.yaml",
        mount="prometheus",
        at="/etc/prometheus",
        entrypoint="promtool",
        args=("check", "config", "/etc/prometheus/prometheus.yaml"),
    ),
    Check(
        service="alertmanager",
        file="alertmanager/alertmanager.yaml",
        mount="alertmanager",
        at="/etc/alertmanager",
        entrypoint="amtool",
        args=("check-config", "/etc/alertmanager/alertmanager.yaml"),
    ),
    Check(
        service="alertmanager",
        file="alertmanager/alertmanager.smoke.yaml",
        mount="alertmanager",
        at="/etc/alertmanager",
        entrypoint="amtool",
        args=("check-config", "/etc/alertmanager/alertmanager.smoke.yaml"),
    ),
    Check(
        service="otel-collector",
        file="collector.yaml",
        args=("validate", "--config=/config/collector.yaml"),
    ),
    Check(
        service="loki",
        file="loki/loki.yaml",
        args=("-config.file=/config/loki/loki.yaml", "-verify-config"),
    ),
    Check(
        service="tempo",
        file="tempo.yaml",
        args=("-config.file=/config/tempo.yaml", "-config.verify=true"),
    ),
)


def run(check: Check, config: Path) -> subprocess.CompletedProcess[str]:
    image = yaml.safe_load(OVERLAY.read_text(encoding="utf-8"))["services"][check.service]["image"]
    entrypoint = ["--entrypoint", check.entrypoint] if check.entrypoint else []
    volume = f"{config / check.mount}:{check.at}:ro"
    return subprocess.run(  # fixed argv, no shell
        [*DOCKER_RUN, "-v", volume, *entrypoint, image, *check.args],
        capture_output=True,
        text=True,
        check=False,
        timeout=TIMEOUT_SECONDS,
    )


@pytest.mark.parametrize("check", CHECKS, ids=lambda c: c.service)
def test_configuration_is_accepted_by_its_own_image(check: Check) -> None:
    done = run(check, MONITORING)

    assert done.returncode == 0, done.stdout + done.stderr


@pytest.mark.parametrize("check", CHECKS, ids=lambda c: c.service)
def test_a_misspelled_key_is_rejected(check: Check, tmp_path: Path) -> None:
    # Proves the check above reads the file, instead of passing whatever it is given.
    config = tmp_path / "monitoring"
    shutil.copytree(MONITORING, config)
    broken = config / check.file
    broken.write_text(broken.read_text(encoding="utf-8") + "\nmisspelled_key: 1\n", "utf-8")

    done = run(check, config)

    assert done.returncode != 0
    assert "misspelled_key" in done.stdout + done.stderr


def test_prometheus_alerts_fire_and_stay_quiet_as_their_tests_say() -> None:
    check = Check(
        service="prometheus",
        file="",
        mount="prometheus",
        at="/etc/prometheus",
        entrypoint="promtool",
        args=("test", "rules", "/etc/prometheus/tests/services.test.yaml"),
    )

    done = run(check, MONITORING)

    assert done.returncode == 0, done.stdout + done.stderr


def amtool(*args: str) -> str:
    check = Check(
        service="alertmanager",
        file="",
        mount="alertmanager",
        at="/etc/alertmanager",
        entrypoint="amtool",
        args=args,
    )
    done = run(check, MONITORING)
    assert done.returncode == 0, done.stdout + done.stderr
    return done.stdout


@pytest.mark.parametrize(
    ("alert", "receiver"),
    [
        ("ErrorWithRequestId", "telegram-errors"),
        ("ErrorWithoutRequestId", "telegram-errors"),
        ("TargetDown", "telegram"),
        ("ManualTest", "telegram"),
    ],
)
def test_alerts_reach_the_right_receiver(alert: str, receiver: str) -> None:
    config = "--config.file=/etc/alertmanager/alertmanager.yaml"

    assert amtool("config", "routes", "test", config, f"alertname={alert}").strip() == receiver


def firing(number: int) -> dict[str, object]:
    return {
        "status": "firing",
        "labels": {"alertname": "ErrorWithRequestId", "request_id": f"id-{number}"},
        "annotations": {
            "summary": f"<b>lỗi</b> số {number}",
            "dashboard_url": f"http://127.0.0.1:13000/d/hub-request?a={number}&b=1",
        },
    }


def render(tmp_path: Path, **data: object) -> str:
    labels = {"alertname": "ErrorWithRequestId", "service_name": "trading", "severity": "critical"}
    config = tmp_path / "config"  # pytest's own directory is private; the container is another user
    config.mkdir()
    (config / "data.json").write_text(
        json.dumps({"status": "firing", "commonLabels": labels, **data}), "utf-8"
    )
    shutil.copy(MONITORING / "alertmanager" / "telegram.tmpl", config)
    check = Check(
        service="alertmanager",
        file="",
        entrypoint="amtool",
        args=(
            "template",
            "render",
            "--template.glob=/config/telegram.tmpl",
            '--template.text={{ template "hub.telegram" . }}',
            "--template.type=html",
            "--template.data=/config/data.json",
        ),
    )
    done = run(check, config)
    assert done.returncode == 0, done.stdout + done.stderr
    return done.stdout


def test_a_message_lists_five_alerts_and_counts_the_rest(tmp_path: Path) -> None:
    message = render(tmp_path, alerts=[firing(n) for n in range(7)])

    assert message.startswith("🚨 ")
    assert "trading" in message.splitlines()[0]
    assert re.findall(r"<code>(id-\d)</code>", message) == [f"id-{n}" for n in range(5)]
    assert message.count("Mở log và trace</a>") == 5
    assert "… và 2 lỗi khác" in message


def test_five_alerts_leave_nothing_to_count(tmp_path: Path) -> None:
    assert "lỗi khác" not in render(tmp_path, alerts=[firing(n) for n in range(5)])


def test_markup_in_a_summary_is_escaped(tmp_path: Path) -> None:
    message = render(tmp_path, alerts=[firing(0)])

    assert "<b>lỗi" not in message
    assert "&lt;b&gt;lỗi" in message


def test_a_resolved_alert_is_announced_as_over(tmp_path: Path) -> None:
    message = render(tmp_path, status="resolved", alerts=[{**firing(0), "status": "resolved"}])

    assert message.startswith("✅ ")
