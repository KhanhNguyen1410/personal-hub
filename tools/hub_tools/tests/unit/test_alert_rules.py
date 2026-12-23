"""Every alert says what happened, where to look and what to do; secrets stay in one container."""

import re
from pathlib import Path
from typing import Any, Final

import pytest
import yaml

ROOT: Final = Path(__file__).parents[4]
MONITORING: Final = ROOT / "deploy" / "monitoring"
RULE_FILES: Final = (
    MONITORING / "loki" / "rules" / "fake" / "errors.yaml",
    MONITORING / "prometheus" / "rules" / "services.yaml",
)
RUNBOOK: Final = "docs/runbooks/alerts.md"
ALERTS: Final = {
    "ErrorWithRequestId": "critical",
    "ErrorWithoutRequestId": "critical",
    "TargetDown": "critical",
    "ObservabilityDown": "warning",
    "SyncStale": "critical",
    "GatewayErrors": "warning",
}
SECRETS: Final = {"alertmanager_bot_token", "alertmanager_chat_id"}


def load(path: Path) -> dict[str, Any]:
    loaded: dict[str, Any] = yaml.safe_load(path.read_text(encoding="utf-8"))
    return loaded


@pytest.fixture(scope="module")
def rules() -> list[dict[str, Any]]:
    return [
        rule for path in RULE_FILES for group in load(path)["groups"] for rule in group["rules"]
    ]


@pytest.fixture(scope="module")
def compose_services() -> dict[str, Any]:
    files = ("compose.yaml", "observability.yaml")
    return {
        f"{file}:{name}": service
        for file in files
        for name, service in load(ROOT / "deploy" / "compose" / file)["services"].items()
    }


def test_alerts_have_the_severity_of_the_plan(rules: list[dict[str, Any]]) -> None:
    assert {rule["alert"]: rule["labels"]["severity"] for rule in rules} == ALERTS


def test_every_alert_links_a_dashboard_and_an_existing_runbook_section(
    rules: list[dict[str, Any]],
) -> None:
    runbook = (ROOT / RUNBOOK).read_text(encoding="utf-8")

    for rule in rules:
        annotations = rule["annotations"]
        assert annotations["summary"]
        assert annotations["dashboard_url"].startswith("http://127.0.0.1:13000/d/")
        assert "hub-" in annotations["dashboard_url"]
        assert annotations["runbook"] == f"{RUNBOOK}#{rule['alert'].lower()}"
        assert f"\n## {rule['alert']}\n" in runbook


def test_error_alerts_open_the_logs_of_their_own_request(rules: list[dict[str, Any]]) -> None:
    url = next(r for r in rules if r["alert"] == "ErrorWithRequestId")["annotations"]

    assert "/d/hub-request?var-request_id={{ $labels.request_id }}" in url["dashboard_url"]
    assert "var-trace_id={{ $labels.trace_id }}" in url["dashboard_url"]


def test_only_alertmanager_holds_the_telegram_secrets(compose_services: dict[str, Any]) -> None:
    holders = {
        name
        for name, service in compose_services.items()
        if SECRETS & set(map(str, service.get("secrets", [])))
    }

    assert holders == {"observability.yaml:alertmanager"}
    assert set(compose_services["observability.yaml:alertmanager"]["secrets"]) == SECRETS


def test_prometheus_watches_alertmanager_and_sends_alerts_to_it() -> None:
    config = load(MONITORING / "prometheus" / "prometheus.yaml")
    platform = next(j for j in config["scrape_configs"] if j["job_name"] == "platform")

    assert {"alertmanager:9093"} in [set(t["targets"]) for t in platform["static_configs"]]
    assert config["alerting"]["alertmanagers"][0]["static_configs"][0]["targets"] == [
        "alertmanager:9093"
    ]


def test_no_token_is_written_in_the_monitoring_files() -> None:
    texts = [p.read_text(encoding="utf-8") for p in MONITORING.rglob("*") if p.is_file()]

    assert [text for text in texts if re.search(r"\d{8,}:[\w-]{30,}", text)] == []


def seconds(duration: str) -> int:
    return int(duration[:-1]) * {"s": 1, "m": 60, "h": 3600}[duration[-1]]


def test_an_error_stays_firing_until_its_group_is_next_sent(
    rules: list[dict[str, Any]],
) -> None:
    # Alertmanager drops an alert that resolved between two messages of its group, and the errors
    # receiver sends no "resolved": such an error would never be reported at all.
    route = load(MONITORING / "alertmanager" / "alertmanager.yaml")["route"]["routes"][0]

    window = re.compile(r"count_over_time\(.*?\[(\w+)\]", re.DOTALL)
    windows = [found for rule in rules for found in window.findall(rule["expr"])]

    assert len(windows) == 2
    assert all(seconds(window) > seconds(route["group_interval"]) for window in windows)


def test_links_reach_back_as_far_as_the_logs_are_kept(rules: list[dict[str, Any]]) -> None:
    # A message is often opened hours later; "the last hour" would then show nothing.
    urls = [rule["annotations"]["dashboard_url"] for rule in rules]

    assert [url for url in urls if not url.endswith("from=now-7d")] == []
