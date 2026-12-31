"""The observability overlay: bounded, local only, and never needed by the application."""

import re
from pathlib import Path
from typing import Any, Final

import pytest
import yaml

ROOT: Final = Path(__file__).parents[4]
COMPOSE_DIR: Final = ROOT / "deploy" / "compose"
TRAEFIK_DIR: Final = ROOT / "deploy" / "traefik"
BUDGET_MIB: Final = 1536
WORKERS: Final = {"learning-worker", "trading-worker", "ops-worker"}
PYTHON_PROCESSES: Final = {"core", "learning", "trading", "ops", "telegram-bot"} | WORKERS


def load(path: Path) -> dict[str, Any]:
    loaded: dict[str, Any] = yaml.safe_load(path.read_text(encoding="utf-8"))
    return loaded


@pytest.fixture(scope="module")
def application() -> dict[str, Any]:
    services: dict[str, Any] = load(COMPOSE_DIR / "compose.yaml")["services"]
    return services


@pytest.fixture(scope="module")
def overlay() -> dict[str, Any]:
    services: dict[str, Any] = load(COMPOSE_DIR / "observability.yaml")["services"]
    return services


@pytest.fixture(scope="module")
def monitoring(application: dict[str, Any], overlay: dict[str, Any]) -> dict[str, Any]:
    """The containers the overlay adds, without what it changes on the existing ones."""
    return {name: service for name, service in overlay.items() if name not in application}


def test_observability_memory_limits_total_1536_mib(monitoring: dict[str, Any]) -> None:
    limits = {name: int(s["mem_limit"].removesuffix("m")) for name, s in monitoring.items()}

    assert sum(limits.values()) == BUDGET_MIB


def test_monitoring_containers_start_only_with_their_profile(monitoring: dict[str, Any]) -> None:
    expected = {"otel-collector", "loki", "tempo", "prometheus", "grafana", "alertmanager"}
    assert expected <= set(monitoring)
    assert all(s["profiles"] == ["observability"] for s in monitoring.values())


def test_every_application_service_ships_logs_through_fluentd(
    application: dict[str, Any], overlay: dict[str, Any]
) -> None:
    drivers = {name: overlay.get(name, {}).get("logging", {}).get("driver") for name in application}

    assert {name for name, driver in drivers.items() if driver != "fluentd"} == set()


def test_log_shipping_never_blocks_a_container(
    application: dict[str, Any], overlay: dict[str, Any]
) -> None:
    for name in application:
        options = overlay[name]["logging"]["options"]
        assert options["fluentd-async"] == "true"
        assert options["fluentd-address"].startswith("127.0.0.1:")


def test_monitoring_containers_do_not_log_into_themselves(monitoring: dict[str, Any]) -> None:
    assert [name for name, service in monitoring.items() if "logging" in service] == []


def test_every_python_process_is_named_traced_and_measured(overlay: dict[str, Any]) -> None:
    for name in PYTHON_PROCESSES:
        env = overlay[name]["environment"]
        assert env["HUB_OBS_SERVICE_NAME"] == name
        assert env["HUB_OBS_TRACES_ENDPOINT"] == "http://otel-collector:4318/v1/traces"
        assert env["HUB_OBS_METRICS_PORT"] == "9464"
        assert ("HUB_OBS_TEMPORAL_METRICS_PORT" in env) == (name in WORKERS)


def test_no_observability_container_mounts_the_docker_socket(overlay: dict[str, Any]) -> None:
    volumes = [str(volume) for s in overlay.values() for volume in s.get("volumes", [])]

    assert [volume for volume in volumes if "docker.sock" in volume] == []


def test_published_ports_bind_to_loopback_only(overlay: dict[str, Any]) -> None:
    ports = [port for service in overlay.values() for port in service.get("ports", [])]

    assert ports
    assert [port for port in ports if not port.startswith("127.0.0.1:")] == []


def test_no_application_service_depends_on_observability(
    application: dict[str, Any], overlay: dict[str, Any], monitoring: dict[str, Any]
) -> None:
    for name, service in application.items():
        needs = set(service.get("depends_on", {})) | set(overlay[name].get("depends_on", {}))
        assert needs.isdisjoint(monitoring), name


def test_traefik_observability_file_only_adds_tracing_and_metrics() -> None:
    plain = load(TRAEFIK_DIR / "traefik.yaml")
    observed = load(TRAEFIK_DIR / "traefik.observability.yaml")

    assert observed.pop("tracing")["serviceName"] == "gateway"
    assert observed.pop("metrics") == {"prometheus": {"entryPoint": "traefik"}}
    assert observed == plain


def test_loki_finds_its_rules_directory() -> None:
    # Loki exits at start when it is missing: it cannot create it in a read-only mount.
    loki = load(ROOT / "deploy" / "monitoring" / "loki" / "loki.yaml")
    inside = Path(loki["ruler"]["storage"]["local"]["directory"])

    assert (ROOT / "deploy" / "monitoring" / "loki" / inside.relative_to("/etc/loki")).is_dir()


def test_traces_lose_the_user_agent_and_the_query_before_they_are_stored() -> None:
    # Our services never record them; Traefik does, and has no switch for it.
    collector = load(ROOT / "deploy" / "monitoring" / "collector.yaml")

    statements = collector["processors"]["transform/traces"]["trace_statements"]
    assert 'delete_key(span.attributes, "user_agent.original")' in statements
    assert 'delete_key(span.attributes, "url.query")' in statements
    assert "transform/traces" in collector["service"]["pipelines"]["traces"]["processors"]


def test_grafana_downloads_nothing_at_start(monitoring: dict[str, Any]) -> None:
    assert monitoring["grafana"]["environment"]["GF_PLUGINS_PREINSTALL_DISABLED"] == "true"


def test_image_tags_are_pinned(monitoring: dict[str, Any]) -> None:
    images = [service["image"] for service in monitoring.values()]

    assert [image for image in images if not re.search(r":v?\d+\.\d+\.\d+$", image)] == []


def test_down_needs_no_variable_of_the_overlay() -> None:
    text = (COMPOSE_DIR / "observability.yaml").read_text(encoding="utf-8")

    assert ":?" not in re.sub(r"#.*", "", text)


def recipe(target: str) -> str:
    makefile = (ROOT / "Makefile").read_text(encoding="utf-8")
    return makefile.split(f"\n{target}:\n", 1)[1].split("\n\n", 1)[0]


def test_down_build_and_reset_always_see_the_overlay() -> None:
    for target in ("down", "build", "db-reset"):
        assert "$(COMPOSE_ALL)" in recipe(target), target


def test_up_loads_the_overlay_only_for_its_profile() -> None:
    up = recipe("up")

    assert "$(if $(filter observability,$(profile)),-f $(OBSERVABILITY_FILE),)" in up
    assert "hub_tools.monitoring_targets $(profile)" in up
    assert up.index("hub_tools.alert_secrets $(profile)") < up.index("$(COMPOSE)")


@pytest.mark.parametrize("name", ["tempo", "loki"])
def test_go_store_collects_garbage_before_its_memory_limit(
    monitoring: dict[str, Any], name: str
) -> None:
    # Without it Go lets the heap double past the limit: reading ~50 traces got Tempo OOM-killed.
    store = monitoring[name]
    soft = int(store["environment"]["GOMEMLIMIT"].removesuffix("MiB"))

    assert soft <= int(store["mem_limit"].removesuffix("m")) * 0.8


def test_provisioning_never_recreates_a_running_postgres() -> None:
    # `db-provision` does not load the overlay: recreating would silently drop the log driver.
    makefile = (ROOT / "Makefile").read_text(encoding="utf-8")
    recipe = makefile.split("\ndb-provision:", 1)[1].split("\n\n", 1)[0]

    assert "up -d --wait --no-recreate postgres" in recipe


def test_postgres_logs_no_row_values_and_no_password_statement() -> None:
    compose = load(ROOT / "deploy" / "compose" / "compose.yaml")
    provision = (ROOT / "deploy" / "compose" / "postgres" / "provision-db.sh").read_text("utf-8")

    assert "log_error_verbosity=terse" in compose["services"]["postgres"]["command"]
    with_password = [part for part in provision.split("<<'SQL'") if " PASSWORD :'password'" in part]
    assert with_password
    for part in with_password:
        statement = part.split(" PASSWORD :'password'")[0]
        assert "SET log_min_error_statement = panic;" in statement
