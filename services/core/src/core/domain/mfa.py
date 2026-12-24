"""Second factor: devices (TOTP) and one-time recovery codes. Plain rules, no I/O."""

import base64
import hashlib
import secrets
import uuid
from collections.abc import Sequence
from dataclasses import dataclass, field
from datetime import datetime
from typing import Final

ONE_TIME_CODE_DIGITS: Final = 6
RECOVERY_CODE_COUNT: Final = 10
RECOVERY_CODE_BYTES: Final = 10  # 80 bits, 16 base32 characters
RECOVERY_GROUP: Final = 4


@dataclass(frozen=True, slots=True, kw_only=True)
class MfaDevice:
    """One authenticator app. `secret` is what the app and the server both compute codes from."""

    id: uuid.UUID
    user_id: uuid.UUID
    secret: str = field(repr=False)
    created_at: datetime


@dataclass(frozen=True, slots=True, kw_only=True)
class Activation:
    """What becomes true at the moment a new device is confirmed."""

    step: int
    code_hashes: Sequence[bytes] = field(repr=False)
    now: datetime


@dataclass(frozen=True, slots=True, kw_only=True)
class MfaSummary:
    confirmed_at: datetime
    recovery_codes_left: int


def normalize_code(typed: str) -> str:
    """People type `123 456` and `abcd-efgh`; compare without spaces, dashes and case."""
    return "".join(typed.replace("-", " ").split()).upper()


def is_one_time_code(code: str) -> bool:
    # WATCH: isdigit() nhận cả chữ số Unicode (`１２３`), nên phải kèm isascii().
    return len(code) == ONE_TIME_CODE_DIGITS and code.isascii() and code.isdigit()


def new_recovery_codes() -> list[str]:
    return [_recovery_code() for _ in range(RECOVERY_CODE_COUNT)]


def _recovery_code() -> str:
    # LEARN: base32 không có 0, 1, 8, 9 nên chép tay ít nhầm với O, I, B.
    text = base64.b32encode(secrets.token_bytes(RECOVERY_CODE_BYTES)).decode()
    return "-".join(text[i : i + RECOVERY_GROUP] for i in range(0, len(text), RECOVERY_GROUP))


def hash_recovery_code(code: str) -> bytes:
    """SHA-256 is enough: the code is 80 random bits, not a password a person chose."""
    return hashlib.sha256(normalize_code(code).encode()).digest()
