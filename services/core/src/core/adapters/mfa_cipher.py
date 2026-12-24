"""Encrypt TOTP secrets at rest, so a leaked database or backup does not leak the second factor.

LEARN: mật khẩu chỉ cần hash, còn secret TOTP phải đọc lại được để tính mã, nên phải mã hoá hai
chiều. Khoá nằm ngoài database (`HUB_CORE_MFA_KEY`).
"""

import base64
import binascii
import os
import uuid
from typing import Final

from cryptography.exceptions import InvalidTag
from cryptography.hazmat.primitives.ciphers.aead import AESGCM

from core.domain.errors import MfaUnavailable

KEY_BYTES: Final = 32
NONCE_BYTES: Final = 12  # what GCM is specified for
BASE64_GROUP: Final = 4


def decode_key(text: str) -> bytes:
    """The 32-byte key behind its base64url text, padded or not.

    Raises:
        ValueError: not base64url, or not 32 bytes. The message never contains the key.
    """
    padded = text + "=" * (-len(text) % BASE64_GROUP)
    try:
        key = base64.b64decode(padded, altchars=b"-_", validate=True)
    except binascii.Error, ValueError:
        key = b""
    if len(key) != KEY_BYTES:
        message = f"the MFA key must be {KEY_BYTES} bytes in base64url"
        raise ValueError(message)
    return key


class MfaCipher:
    """AES-256-GCM. Without a key every call fails: a missing key must never mean "no 2FA"."""

    def __init__(self, key: str | None) -> None:
        self._aead = AESGCM(decode_key(key)) if key else None

    def seal(self, secret: str, *, user_id: uuid.UUID) -> bytes:
        # WATCH: nonce phải mới mỗi lần; dùng lại nonce với cùng khoá là vỡ GCM.
        nonce = os.urandom(NONCE_BYTES)
        return nonce + self._require().encrypt(nonce, secret.encode(), user_id.bytes)

    def open(self, sealed: bytes, *, user_id: uuid.UUID) -> str:
        # LEARN: user_id là AAD (không mã hoá nhưng có xác thực): chép dòng DB sang user khác thì
        # giải mã thất bại.
        nonce, body = sealed[:NONCE_BYTES], sealed[NONCE_BYTES:]
        try:
            return self._require().decrypt(nonce, body, user_id.bytes).decode()
        except InvalidTag as err:
            raise MfaUnavailable from err

    def _require(self) -> AESGCM:
        if self._aead is None:
            raise MfaUnavailable
        return self._aead
