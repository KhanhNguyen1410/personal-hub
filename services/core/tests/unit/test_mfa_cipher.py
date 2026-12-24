"""Encryption of TOTP secrets at rest."""

import base64
import uuid

import pytest

from core.adapters.mfa_cipher import MfaCipher
from core.domain.errors import MfaUnavailable

KEY = base64.urlsafe_b64encode(bytes(range(32))).decode()
OTHER_KEY = base64.urlsafe_b64encode(bytes(range(1, 33))).decode()
ME, SOMEONE_ELSE = uuid.UUID(int=1), uuid.UUID(int=2)
SECRET = base64.b32encode(b"1234567890").decode()


def test_sealed_secret_opens_for_its_user() -> None:
    sealed = MfaCipher(KEY).seal(SECRET, user_id=ME)

    assert SECRET.encode() not in sealed
    assert MfaCipher(KEY).open(sealed, user_id=ME) == SECRET


def test_sealed_secret_of_another_user_is_refused() -> None:
    # Copying a row in the database must not move a device to another account.
    sealed = MfaCipher(KEY).seal(SECRET, user_id=SOMEONE_ELSE)

    with pytest.raises(MfaUnavailable):
        MfaCipher(KEY).open(sealed, user_id=ME)


def test_wrong_key_is_refused() -> None:
    sealed = MfaCipher(KEY).seal(SECRET, user_id=ME)

    with pytest.raises(MfaUnavailable):
        MfaCipher(OTHER_KEY).open(sealed, user_id=ME)


def test_missing_key_is_refused() -> None:
    sealed = MfaCipher(KEY).seal(SECRET, user_id=ME)

    with pytest.raises(MfaUnavailable):
        MfaCipher(None).open(sealed, user_id=ME)
    with pytest.raises(MfaUnavailable):
        MfaCipher(None).seal(SECRET, user_id=ME)


def test_the_same_secret_seals_differently_each_time() -> None:
    cipher = MfaCipher(KEY)

    assert cipher.seal(SECRET, user_id=ME) != cipher.seal(SECRET, user_id=ME)


def test_repr_does_not_show_the_key() -> None:
    assert KEY not in repr(MfaCipher(KEY))
