"""The merged Compose configuration of staging, as `docker compose` itself reads it."""

import json
import re
import subprocess
from pathlib import Path
from typing import Any, Final

import pytest
import yaml

import hub_deploy
from hub_tools.staging_config import staging_config
from hub_tools.staging_secrets import GENERATED

pytestmark = pytest.mark.integration

ROOT: Final = Path(__file__).parents[4]
ORIGIN: Final = hub_deploy.Config().origin
MIGRATIONS: Final = {
    "core-migrate",
    "learning-migrate",
    "trading-migrate",
    "ops-migrate",
    "temporal-schema",
}
JOBS: Final = MIGRATIONS | {"temporal-namespace"}
API: Final = {"core", "learning", "trading", "ops"}
WORKERS: Final = {"learning-worker", "trading-worker", "ops-worker"}
SITES: Final = {"web", "landing", "gateway"}
LASTING: Final = API | WORKERS | SITES | {"postgres", "temporal", "temporal-ui"}


@pytest.fixture(scope="module")
def config() -> dict[str, Any]:
    return staging_config()


@pytest.fixture(scope="module")
def services(config: dict[str, Any]) -> dict[str, Any]:
    found: dict[str, Any] = config["services"]
    return found


@pytest.fixture(scope="module")
def dev() -> dict[str, Any]:
    text = (ROOT / "deploy/compose/compose.yaml").read_text(encoding="utf-8")
    found: dict[str, Any] = yaml.safe_load(text)["services"]
    return found


def published(services: dict[str, Any]) -> set[tuple[str, str, str, int, str]]:
    return {
        (name, port.get("host_ip", ""), port["published"], port["target"], port["protocol"])
        for name, service in services.items()
        for port in service.get("ports", [])
    }


def test_only_the_gateway_publishes_public_ports(services: dict[str, Any]) -> None:
    # 0.0.0.0, not empty: without an address Docker listens on IPv6 too and hides who calls.
    assert published(services) == {
        ("gateway", "0.0.0.0", "80", 80, "tcp"),
        ("gateway", "0.0.0.0", "443", 443, "tcp"),
        ("temporal-ui", "127.0.0.1", "8233", 8080, "tcp"),
    }


def test_every_image_is_a_digest(services: dict[str, Any]) -> None:
    images = {name: service["image"] for name, service in services.items()}
    loose = {n: image for n, image in images.items() if not hub_deploy.PINNED.fullmatch(image)}

    assert loose == {}


def test_images_of_others_are_the_versions_of_the_dev_stack(
    services: dict[str, Any], dev: dict[str, Any]
) -> None:
    ours = re.compile(r"personal-hub-")
    others = {name for name in services if not ours.match(dev[name]["image"])}

    assert {n: services[n]["image"].split("@")[0] for n in others} == {
        n: dev[n]["image"] for n in others
    }


def test_no_service_is_built_on_the_host(services: dict[str, Any]) -> None:
    assert [name for name, service in services.items() if "build" in service] == []


def test_core_has_no_dev_credentials(services: dict[str, Any]) -> None:
    names = services["core"]["environment"].keys()

    assert [n for n in names if n.startswith(("HUB_DEV_", "HUB_SERVICE_SECRET_"))] == []


def test_mfa_is_required_in_staging(services: dict[str, Any]) -> None:
    env = services["core"]["environment"]

    assert env["HUB_CORE_MFA_REQUIRED"] == "true"
    assert env["HUB_CORE_MFA_KEY"]


def test_core_checks_the_signing_keys_the_server_decrypted(services: dict[str, Any]) -> None:
    keys = [v for v in services["core"]["volumes"] if v["target"] == "/keys"]

    assert services["core"]["environment"]["HUB_CORE_STRICT_KEY_PERMISSIONS"] == "true"
    assert [(v["source"], v["read_only"]) for v in keys] == [("/placeholder", True)]


def test_every_public_address_is_the_staging_domain(config: dict[str, Any]) -> None:
    services = config["services"]

    assert services["core"]["environment"]["HUB_CORE_PUBLIC_ORIGIN"] == ORIGIN
    assert services["core"]["environment"]["HUB_CORE_ISSUER"] == f"{ORIGIN}/api/core"
    assert services["learning"]["environment"]["HUB_AUTH_ISSUER"] == f"{ORIGIN}/api/core"
    assert services["trading"]["environment"]["HUB_AUTH_ISSUER"] == f"{ORIGIN}/api/core"
    assert services["ops"]["environment"]["HUB_AUTH_ISSUER"] == f"{ORIGIN}/api/core"
    assert services["gateway"]["environment"]["HUB_CORE_PUBLIC_ORIGIN"] == ORIGIN
    assert services["landing"]["environment"]["HUB_PUBLIC_ORIGIN"] == ORIGIN
    assert "localhost" not in str({n: s.get("environment") for n, s in services.items()})


def test_every_service_restarts_and_caps_its_log(services: dict[str, Any]) -> None:
    restarts = {name: service.get("restart") for name, service in services.items()}
    logs = [service.get("logging") for service in services.values()]

    # `always` would start services after a reboot in the middle of a restore.
    assert restarts == dict.fromkeys(JOBS, "no") | dict.fromkeys(LASTING, "unless-stopped")
    capped = {"driver": "json-file", "options": {"max-size": "10m", "max-file": "3"}}
    assert logs == [capped] * len(services)


def test_every_job_says_when_it_runs(services: dict[str, Any]) -> None:
    found = {n: s["labels"]["hub.deploy.step"] for n, s in services.items() if n in JOBS}

    assert found == dict.fromkeys(MIGRATIONS, "migrate") | {"temporal-namespace": "setup"}


def test_workers_start_after_the_namespace_exists(config: dict[str, Any]) -> None:
    sorted_out = hub_deploy.Services.parse(json.dumps(config))

    assert set(sorted_out.after_setup) == {"learning-worker", "ops-worker", "temporal-ui"}


def test_only_the_worker_that_needs_the_exchange_may_be_down(config: dict[str, Any]) -> None:
    assert hub_deploy.Services.parse(json.dumps(config)).optional == ("trading-worker",)


def test_ops_holds_no_docker_socket_and_no_capability(services: dict[str, Any]) -> None:
    """Whoever takes over `ops` must not get the host with it (ADR-022)."""
    assert not any("docker.sock" in str(service.get("volumes")) for service in services.values())
    for ops in (services["ops"], services["ops-worker"]):
        assert ops["cap_drop"] == ["ALL"]
        assert ops["security_opt"] == ["no-new-privileges:true"]
        assert ops["read_only"] is True


def test_only_the_ops_worker_reaches_the_runner(services: dict[str, Any]) -> None:
    """Whoever reaches the socket of `hub-runner` can ask the host for a restart (ADR-022)."""
    mounts = [
        (name, volume["source"], volume["target"], volume.get("read_only"))
        for name, service in services.items()
        for volume in service.get("volumes", [])
        if "hub-runner" in volume.get("source", "")
    ]

    # The folder, not the socket: a socket made again later is still seen by the container.
    assert mounts == [("ops-worker", "/run/hub-runner", "/run/hub-runner", True)]


def test_staging_watches_both_workers(services: dict[str, Any]) -> None:
    for name in ("ops", "ops-worker"):
        watched = json.loads(services[name]["environment"]["HUB_OPS_WATCHED"])

        assert {"learning-worker", "trading-worker"} <= set(watched)


def test_the_traefik_dashboard_is_off(services: dict[str, Any]) -> None:
    text = (ROOT / "deploy/traefik/traefik.staging.yaml").read_text(encoding="utf-8")

    assert "api" not in yaml.safe_load(text)
    [flag] = services["gateway"]["command"]
    assert flag == "--configFile=/etc/traefik/config/traefik.staging.yaml"


def test_certificates_survive_a_deploy(services: dict[str, Any]) -> None:
    """Asking for a new one at every deploy would run into the weekly limit of Let's Encrypt."""
    static = yaml.safe_load((ROOT / "deploy/traefik/traefik.staging.yaml").read_text("utf-8"))
    stores = [r["acme"]["storage"] for r in static["certificatesResolvers"].values()]
    [volume] = [v for v in services["gateway"]["volumes"] if v["type"] == "volume"]

    assert len(set(stores)) == len(stores) == 2
    assert all(Path(store).parent == Path(volume["target"]) for store in stores)


def test_no_telegram_bot_and_no_monitoring(services: dict[str, Any]) -> None:
    assert set(services) == JOBS | LASTING
    assert not services["core"]["environment"]["HUB_CORE_TELEGRAM_URL"]


def test_the_project_name_and_volumes_are_the_ones_backup_looks_for(config: dict[str, Any]) -> None:
    assert config["name"] == "personal-hub-staging"
    assert {"postgres_data", "learning_files"} <= set(config["volumes"])
    assert [n for n, s in config["services"].items() if "container_name" in s] == []


def test_staging_env_holds_no_secret() -> None:
    names = re.findall(
        r"^(\w+)=", (ROOT / "deploy/compose/staging.env").read_text("utf-8"), re.MULTILINE
    )

    assert set(names) & set(GENERATED) == set()


def test_make_prints_the_merged_configuration() -> None:
    command = ["make", "staging-config"]
    result = subprocess.run(
        command, cwd=ROOT, capture_output=True, text=True, check=True, timeout=120
    )

    assert "personal-hub-staging" in result.stdout
