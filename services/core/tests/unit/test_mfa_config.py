"""2FA is on unless a file says otherwise: `.env.example` (dev, CI) is the only one that does."""

from pathlib import Path

import yaml

from hub_tools.env_file import GENERATED_SECRETS

REPO_ROOT = Path(__file__).parents[4]


def core_environment() -> dict[str, str]:
    compose = yaml.safe_load((REPO_ROOT / "deploy/compose/compose.yaml").read_text("utf-8"))
    return dict(compose["services"]["core"]["environment"])


def test_compose_requires_mfa_when_the_variable_is_missing() -> None:
    assert core_environment()["HUB_CORE_MFA_REQUIRED"] == "${HUB_CORE_MFA_REQUIRED:-true}"


def test_compose_passes_the_key_without_a_default_value() -> None:
    assert core_environment()["HUB_CORE_MFA_KEY"] == "${HUB_CORE_MFA_KEY:-}"


def test_dev_and_ci_switch_mfa_off_in_the_example_file() -> None:
    lines = (REPO_ROOT / ".env.example").read_text("utf-8").splitlines()

    assert "HUB_CORE_MFA_REQUIRED=false" in lines
    assert not any(line.startswith("HUB_CORE_MFA_KEY=") for line in lines)


def test_make_setup_generates_the_key() -> None:
    assert "HUB_CORE_MFA_KEY" in GENERATED_SECRETS
