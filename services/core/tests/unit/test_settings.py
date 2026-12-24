"""Startup rules of `core`'s configuration."""

import base64
import secrets

import pytest
from pydantic import ValidationError

from core.settings import CoreSettings

KEY = base64.urlsafe_b64encode(bytes(32)).decode()


@pytest.fixture(autouse=True)
def environment(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("HUB_CORE_PUBLIC_ORIGIN", "https://hub.test")
    monkeypatch.setenv("HUB_CORE_ISSUER", "https://hub.test/api/core")
    monkeypatch.delenv("HUB_CORE_MFA_REQUIRED", raising=False)
    monkeypatch.delenv("HUB_CORE_MFA_KEY", raising=False)


def test_mfa_is_required_by_default(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("HUB_CORE_MFA_KEY", KEY)

    assert CoreSettings().mfa_required is True


@pytest.mark.parametrize("value", [None, ""])  # Compose passes an unset variable as ""
def test_required_mfa_without_a_key_stops_startup(
    monkeypatch: pytest.MonkeyPatch, value: str | None
) -> None:
    if value is not None:
        monkeypatch.setenv("HUB_CORE_MFA_KEY", value)

    with pytest.raises(ValidationError, match="HUB_CORE_MFA_KEY"):
        CoreSettings()


@pytest.mark.parametrize("key", ["too-short-but-secret", KEY + "AAAA", "not base64 at all " * 3])
def test_malformed_key_is_refused_without_echoing_it(
    monkeypatch: pytest.MonkeyPatch, key: str
) -> None:
    monkeypatch.setenv("HUB_CORE_MFA_KEY", key)

    with pytest.raises(ValidationError, match="32 bytes") as err:
        CoreSettings()

    assert key.strip() not in str(err.value)


def test_mfa_can_be_switched_off_without_a_key(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("HUB_CORE_MFA_REQUIRED", "false")
    monkeypatch.setenv("HUB_CORE_MFA_KEY", "")

    settings = CoreSettings()

    assert (settings.mfa_required, settings.mfa_key) == (False, None)


def test_the_generated_key_of_make_setup_is_accepted(monkeypatch: pytest.MonkeyPatch) -> None:
    # hub_tools.env_file writes token_urlsafe(32): 43 characters, no padding.
    monkeypatch.setenv("HUB_CORE_MFA_KEY", secrets.token_urlsafe(32))

    assert CoreSettings().mfa_key is not None
