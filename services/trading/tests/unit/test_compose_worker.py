"""Compose, Makefile and `.env.example` give `trading-worker` what it needs to run (Task 8)."""

import re
from pathlib import Path
from typing import Any

import pytest
import yaml

ROOT = Path(__file__).parents[4]
COMPOSE = ROOT / "deploy" / "compose" / "compose.yaml"
MAKEFILE = ROOT / "Makefile"
ENV_EXAMPLE = ROOT / ".env.example"
ENV_FILE_PY = ROOT / "tools" / "hub_tools" / "src" / "hub_tools" / "env_file.py"


@pytest.fixture(scope="module")
def services() -> dict[str, Any]:
    loaded: dict[str, Any] = yaml.safe_load(COMPOSE.read_text(encoding="utf-8"))
    services: dict[str, Any] = loaded["services"]
    return services


def test_trading_worker_runs_the_worker_module(services: dict[str, Any]) -> None:
    worker = services["trading-worker"]

    assert worker["command"] == ["python", "-m", "trading.worker"]
    assert worker["profiles"] == ["trading-worker"]  # Task 5 ruling: needs the secret files
    assert worker["mem_limit"] == "160m"
    assert worker["restart"] == "on-failure"


def test_trading_worker_knows_temporal_core_and_its_own_client_identity(
    services: dict[str, Any],
) -> None:
    env = services["trading-worker"]["environment"]

    assert env["HUB_TEMPORAL_ADDRESS"] == "temporal:7233"
    assert env["HUB_TEMPORAL_NAMESPACE"] == "hub"
    assert env["HUB_TRADING_CORE_URL"] == "http://core:8000"
    assert env["HUB_SERVICE_CLIENT_TOKEN_URL"] == "http://core:8000/v1/auth/token"
    assert env["HUB_SERVICE_CLIENT_CLIENT_ID"] == "trading-worker"
    assert "HUB_SERVICE_SECRET_TRADING_WORKER" in env["HUB_SERVICE_CLIENT_CLIENT_SECRET"]
    assert env["HUB_DB_USER"] == "trading_svc"
    assert env["HUB_TRADING_BYBIT_ENVIRONMENT"] == "testnet"


def test_trading_worker_waits_for_temporal_and_its_migrations(services: dict[str, Any]) -> None:
    depends = services["trading-worker"]["depends_on"]

    assert depends["temporal-namespace"]["condition"] == "service_completed_successfully"
    assert depends["trading-migrate"]["condition"] == "service_completed_successfully"


def test_trading_api_can_reach_temporal_to_start_the_kill_switch(services: dict[str, Any]) -> None:
    env = services["trading"]["environment"]

    assert env["HUB_TEMPORAL_ADDRESS"] == "temporal:7233"
    assert env["HUB_TEMPORAL_NAMESPACE"] == "hub"


def test_the_service_secret_of_trading_worker_is_generated_and_documented() -> None:
    assert "HUB_SERVICE_SECRET_TRADING_WORKER" in ENV_FILE_PY.read_text(encoding="utf-8")
    assert "HUB_SERVICE_SECRET_TRADING_WORKER" in ENV_EXAMPLE.read_text(encoding="utf-8")
    assert "HUB_SERVICE_SECRET_TRADING_WORKER" in COMPOSE.read_text(encoding="utf-8")


def seed_target() -> str:
    text = MAKEFILE.read_text(encoding="utf-8")
    match = re.search(r"^seed-service-clients:\n((?:\t.*\n)+)", text, re.MULTILINE)
    assert match, "seed-service-clients is missing"
    return match.group(1)


def seed_line(client_id: str) -> str:
    return next(e for e in seed_target().splitlines() if f"--client-id {client_id}" in e)


def test_seed_service_clients_registers_trading_worker_with_the_approval_scopes() -> None:
    line = seed_line("trading-worker")

    assert "--secret-env HUB_SERVICE_SECRET_TRADING_WORKER" in line
    scopes = set(re.findall(r"--scope (\S+)", line))
    assert scopes == {"approval:create", "approval:read", "notify:send"}


def test_seed_service_clients_lets_telegram_bot_kill() -> None:
    line = seed_line("telegram-bot")

    assert "--scope trading:kill" in line


@pytest.mark.parametrize(
    "target", ["trading-signal", "trading-inspect", "trading-scan", "trading-record-fixtures"]
)
def test_makefile_has_the_trading_operator_targets(target: str) -> None:
    text = MAKEFILE.read_text(encoding="utf-8")

    assert re.search(rf"^{target}:", text, re.MULTILINE)
    assert target in text.split(".PHONY:")[1].splitlines()[0]


def test_only_trading_worker_holds_the_bybit_secrets_and_none_reach_the_others(
    services: dict[str, Any],
) -> None:
    assert services["trading-worker"]["secrets"] == [
        "bybit_api_key",
        "bybit_api_secret",
    ]
    for name, service in services.items():
        if name != "trading-worker":
            assert not service.get("secrets"), name
    api_env = services["trading"]["environment"]
    assert not [k for k in api_env if "BYBIT" in k and k != "HUB_TRADING_BYBIT_ENVIRONMENT"]
