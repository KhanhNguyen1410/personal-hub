"""The dashboards are complete from git and agree with what points at them and what feeds them."""

import json
import re
from collections.abc import Iterator
from pathlib import Path
from typing import Any, Final

import pytest
import yaml

ROOT: Final = Path(__file__).parents[4]
MONITORING: Final = ROOT / "deploy" / "monitoring"
GRAFANA: Final = MONITORING / "grafana"
RULE_FILES: Final = (
    MONITORING / "loki" / "rules" / "fake" / "errors.yaml",
    MONITORING / "prometheus" / "rules" / "services.yaml",
)
UIDS: Final = {"hub-overview", "hub-trading-worker", "hub-request"}
DECLARED_METRIC: Final = re.compile(r'(?:Counter|Gauge|Histogram)\(\s*"(hub_\w+)"')
USED_METRIC: Final = re.compile(r"\bhub_\w+")
HISTOGRAM_SUFFIX: Final = re.compile(r"_(bucket|count|sum)$")


def load_yaml(path: Path) -> dict[str, Any]:
    loaded: dict[str, Any] = yaml.safe_load(path.read_text(encoding="utf-8"))
    return loaded


def panels_of(dashboard: dict[str, Any]) -> Iterator[dict[str, Any]]:
    for panel in dashboard["panels"]:
        yield panel
        yield from panel.get("panels", [])


@pytest.fixture(scope="module")
def dashboards() -> dict[str, dict[str, Any]]:
    loaded = [
        json.loads(path.read_text(encoding="utf-8"))
        for path in (GRAFANA / "dashboards").glob("*.json")
    ]
    return {dashboard["uid"]: dashboard for dashboard in loaded}


@pytest.fixture(scope="module")
def datasource_uids() -> set[str]:
    config = load_yaml(GRAFANA / "provisioning" / "datasources" / "hub.yaml")
    return {source["uid"] for source in config["datasources"]}


def variables_of(dashboard: dict[str, Any]) -> set[str]:
    return {variable["name"] for variable in dashboard.get("templating", {}).get("list", [])}


def test_there_is_one_file_per_dashboard_named_after_its_uid() -> None:
    files = {
        path.stem: json.loads(path.read_text(encoding="utf-8"))["uid"]
        for path in (GRAFANA / "dashboards").glob("*.json")
    }

    assert files == {uid: uid for uid in UIDS}


def test_grafana_loads_the_dashboards_from_the_mounted_directory() -> None:
    [provider] = load_yaml(GRAFANA / "provisioning" / "dashboards" / "hub.yaml")["providers"]
    compose = load_yaml(ROOT / "deploy" / "compose" / "observability.yaml")
    volumes = compose["services"]["grafana"]["volumes"]

    assert f"../monitoring/grafana/dashboards:{provider['options']['path']}:ro" in volumes
    assert provider["allowUiUpdates"] is False


def test_every_panel_and_query_uses_a_provisioned_datasource(
    dashboards: dict[str, dict[str, Any]], datasource_uids: set[str]
) -> None:
    used = {
        (uid, panel["title"], source["datasource"]["uid"])
        for uid, dashboard in dashboards.items()
        for panel in panels_of(dashboard)
        for source in (panel, *panel.get("targets", []))
    }

    assert used
    assert [entry for entry in used if entry[2] not in datasource_uids] == []


def test_every_hub_metric_on_a_dashboard_is_declared_by_the_code(
    dashboards: dict[str, dict[str, Any]],
) -> None:
    sources = [*ROOT.glob("libs/*/src/**/*.py"), *ROOT.glob("services/*/src/**/*.py")]
    declared = {
        name for path in sources for name in DECLARED_METRIC.findall(path.read_text("utf-8"))
    }
    used = {
        name
        for dashboard in dashboards.values()
        for panel in panels_of(dashboard)
        for target in panel.get("targets", [])
        for name in USED_METRIC.findall(target.get("expr", ""))
    }

    assert used
    unknown = {n for n in used - declared if HISTOGRAM_SUFFIX.sub("", n) not in declared}
    assert unknown == set()


def test_alert_links_open_existing_dashboards_with_existing_variables(
    dashboards: dict[str, dict[str, Any]],
) -> None:
    urls = [
        rule["annotations"]["dashboard_url"]
        for path in RULE_FILES
        for group in load_yaml(path)["groups"]
        for rule in group["rules"]
    ]

    assert urls
    for url in urls:
        # The uid may be chosen by a template, so every `hub-…` word before the query counts.
        linked = re.findall(r"hub-[a-z-]+", url.split("?")[0])
        assert linked, url
        for uid in linked:
            assert uid in dashboards, url
            assert set(re.findall(r"var-(\w+)=", url)) <= variables_of(dashboards[uid]), url
