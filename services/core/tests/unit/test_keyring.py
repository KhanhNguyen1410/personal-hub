"""Signing keys on disk: load, publish, rotate."""

from datetime import UTC, datetime, timedelta
from pathlib import Path

import jwt
import pytest

from core.adapters.keys.keyring import KeyringError, load_keyring, public_jwks, rotate

T0 = datetime(2026, 12, 18, 9, 0, 0, tzinfo=UTC)


def test_newest_key_signs_and_all_keys_are_published(tmp_path: Path) -> None:
    old = rotate(tmp_path, now=T0)
    new = rotate(tmp_path, now=T0 + timedelta(minutes=30))

    keyring = load_keyring(tmp_path, strict_permissions=False)

    assert keyring.signing_kid == new
    assert {key["kid"] for key in public_jwks(keyring)["keys"]} == {old, new}


def test_kid_is_the_utc_timestamp_of_creation(tmp_path: Path) -> None:
    assert rotate(tmp_path, now=T0) == "20261218T090000Z"


def test_published_keys_are_public_only(tmp_path: Path) -> None:
    rotate(tmp_path, now=T0)

    (key,) = public_jwks(load_keyring(tmp_path, strict_permissions=False))["keys"]

    assert key["kty"] == "RSA"
    assert key["alg"] == "RS256"
    assert key["use"] == "sig"
    assert not {"d", "p", "q", "dp", "dq", "qi"} & key.keys()
    jwt.PyJWK(key)  # a verifier can load it


def test_rotate_keeps_two_newest_keys(tmp_path: Path) -> None:
    for minutes in (0, 20, 40):
        rotate(tmp_path, now=T0 + timedelta(minutes=minutes))

    kids = sorted(path.stem for path in tmp_path.glob("*.pem"))

    assert kids == ["20261218T092000Z", "20261218T094000Z"]


def test_empty_key_directory_fails_fast(tmp_path: Path) -> None:
    with pytest.raises(KeyringError, match="no signing keys"):
        load_keyring(tmp_path, strict_permissions=False)


def test_missing_key_directory_fails_fast(tmp_path: Path) -> None:
    with pytest.raises(KeyringError, match="no signing keys"):
        load_keyring(tmp_path / "absent", strict_permissions=False)


def test_unreadable_key_file_fails_with_its_name(tmp_path: Path) -> None:
    (tmp_path / "20261218T090000Z.pem").write_text("not a key", encoding="utf-8")

    with pytest.raises(KeyringError, match="20261218T090000Z"):
        load_keyring(tmp_path, strict_permissions=False)


def test_rotating_twice_in_the_same_second_is_a_clear_error(tmp_path: Path) -> None:
    rotate(tmp_path, now=T0)

    with pytest.raises(KeyringError, match="already exists"):
        rotate(tmp_path, now=T0)

    assert len(list(tmp_path.glob("*.pem"))) == 1  # the existing key is untouched
