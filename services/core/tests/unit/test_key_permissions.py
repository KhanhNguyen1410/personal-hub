"""Startup refuses a private signing key that other accounts on the machine can read."""

from datetime import UTC, datetime
from pathlib import Path

import pytest
from core_fakes import RecordingSignaler
from pydantic import SecretStr

from core.adapters.keys.keyring import KeyringError, load_keyring, rotate
from core.bootstrap import create_app
from core.settings import CoreSettings
from hub_common.db import DatabaseSettings

T0 = datetime(2026, 12, 24, 9, 0, 0, tzinfo=UTC)


@pytest.fixture
def key(tmp_path: Path) -> Path:
    return tmp_path / f"{rotate(tmp_path, now=T0)}.pem"


def start_core(keys_dir: Path) -> None:
    settings = CoreSettings(
        public_origin="https://hub.test",
        issuer="https://hub.test/api/core",
        keys_dir=keys_dir,
        mfa_required=False,
    )
    database = DatabaseSettings(host="db.invalid", name="hub", user="u", password=SecretStr("p"))
    create_app(settings, database, signaler=RecordingSignaler())


def test_group_readable_key_stops_startup_when_strict(
    key: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("HUB_CORE_STRICT_KEY_PERMISSIONS", "true")
    key.chmod(0o440)

    with pytest.raises(KeyringError, match="chmod 0400"):
        start_core(key.parent)


@pytest.mark.parametrize("mode", [0o440, 0o404, 0o420, 0o644])
def test_strict_loading_refuses_any_access_for_others(key: Path, mode: int) -> None:
    key.chmod(mode)

    with pytest.raises(KeyringError) as err:
        load_keyring(key.parent, strict_permissions=True)

    assert key.name in str(err.value)
    assert f"{mode:04o}" in str(err.value)
    assert not any(line in str(err.value) for line in key.read_text("utf-8").splitlines())


@pytest.mark.parametrize("mode", [0o400, 0o600])
def test_strict_loading_accepts_a_key_only_its_owner_can_read(key: Path, mode: int) -> None:
    key.chmod(mode)

    assert load_keyring(key.parent, strict_permissions=True).signing_kid == key.stem


def test_one_open_key_among_private_ones_is_enough_to_refuse(key: Path) -> None:
    key.chmod(0o400)
    newer = rotate(key.parent, now=T0.replace(hour=10))

    with pytest.raises(KeyringError, match=newer):
        load_keyring(key.parent, strict_permissions=True)


def test_dev_keys_open_to_everyone_still_start_core_by_default(
    key: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.delenv("HUB_CORE_STRICT_KEY_PERMISSIONS", raising=False)
    key.chmod(0o644)

    start_core(key.parent)
