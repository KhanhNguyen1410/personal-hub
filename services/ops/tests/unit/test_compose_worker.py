"""Compose, Makefile and `.env.example` give `ops-worker` what it needs to run, and no more."""

import json
import re
from pathlib import Path
from typing import Any

import pytest
import yaml

ROOT = Path(__file__).parents[4]
SECRET = "HUB_SERVICE_SECRET_OPS_WORKER"


@pytest.fixture(scope="module")
def services() -> dict[str, Any]:
    text = (ROOT / "deploy/compose/compose.yaml").read_text(encoding="utf-8")
    services: dict[str, Any] = yaml.safe_load(text)["services"]
    return services


def test_the_worker_has_a_profile_of_its_own(services: dict[str, Any]) -> None:
    """CI stops `learning-worker` on purpose: a running `ops-worker` would ask about it."""
    worker = services["ops-worker"]

    assert worker["command"] == ["python", "-m", "ops.worker"]
    assert worker["profiles"] == ["ops-worker"]
    assert (worker["mem_limit"], worker["restart"]) == ("192m", "on-failure")


def test_the_worker_holds_no_right_on_the_host(services: dict[str, Any]) -> None:
    worker = services["ops-worker"]

    assert worker["cap_drop"] == ["ALL"]
    assert worker["security_opt"] == ["no-new-privileges:true"]
    assert worker["read_only"] is True
    assert "volumes" not in worker  # the runner exists only on the server


def test_the_worker_knows_temporal_core_and_its_own_identity(services: dict[str, Any]) -> None:
    env = services["ops-worker"]["environment"]

    assert env["HUB_TEMPORAL_ADDRESS"] == "temporal:7233"
    assert env["HUB_OPS_CORE_URL"] == "http://core:8000"
    assert env["HUB_SERVICE_CLIENT_CLIENT_ID"] == "ops-worker"
    assert SECRET in env["HUB_SERVICE_CLIENT_CLIENT_SECRET"]
    assert env["HUB_DB_USER"] == "ops_svc"


def test_the_page_and_the_worker_watch_the_same(services: dict[str, Any]) -> None:
    api, worker = (services[n]["environment"]["HUB_OPS_WATCHED"] for n in ("ops", "ops-worker"))

    assert api == worker
    assert "trading-worker" not in json.loads(worker)  # it does not run on every dev machine


def test_the_worker_may_ask_but_not_decide() -> None:
    text = (ROOT / "Makefile").read_text(encoding="utf-8")
    [line] = [e for e in text.splitlines() if "--client-id ops-worker" in e]

    assert f"--secret-env {SECRET}" in line
    expected = {"approval:create", "approval:read", "notify:send"}
    assert set(re.findall(r"--scope (\S+)", line)) == expected
    staging = json.loads((ROOT / "deploy/staging.json").read_text(encoding="utf-8"))
    [client] = [c for c in staging["service_clients"] if c["client_id"] == "ops-worker"]
    assert (client["secret_env"], set(client["scopes"])) == (SECRET, expected)


def test_the_secret_is_generated_and_documented() -> None:
    for file in (".env.example", "tools/hub_tools/src/hub_tools/env_file.py"):
        assert SECRET in (ROOT / file).read_text(encoding="utf-8")
