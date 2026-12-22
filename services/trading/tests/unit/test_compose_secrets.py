"""The OKX key reaches `trading-worker` only, as files (ADR-016)."""

from pathlib import Path
from typing import Any

import pytest
import yaml

COMPOSE = Path(__file__).parents[4] / "deploy" / "compose" / "compose.yaml"
SECRETS = {"okx_api_key", "okx_api_secret", "okx_api_passphrase"}


@pytest.fixture(scope="module")
def compose() -> dict[str, Any]:
    loaded: dict[str, Any] = yaml.safe_load(COMPOSE.read_text(encoding="utf-8"))
    return loaded


def test_only_trading_worker_mounts_the_okx_secrets(compose: dict[str, Any]) -> None:
    holders = {
        name
        for name, service in compose["services"].items()
        if SECRETS & set(service.get("secrets", []))
    }

    assert holders == {"trading-worker"}
    assert set(compose["services"]["trading-worker"]["secrets"]) == SECRETS


def test_secrets_are_files_under_the_ignored_var_directory(compose: dict[str, Any]) -> None:
    files = {name: spec["file"] for name, spec in compose["secrets"].items()}

    assert set(files) == SECRETS
    assert all(path.startswith("../../var/") for path in files.values())


def test_no_service_passes_the_key_through_environment(compose: dict[str, Any]) -> None:
    for name, service in compose["services"].items():
        env = service.get("environment") or {}
        names = env if isinstance(env, dict) else [e.split("=")[0] for e in env]
        assert not [n for n in names if "OKX_API" in n or "PASSPHRASE" in n], name


def test_trading_worker_stays_out_of_the_profile_ci_uses(compose: dict[str, Any]) -> None:
    assert compose["services"]["trading-worker"]["profiles"] == ["trading-worker"]
