"""RS256 signing keys as PEM files: `<kid>.pem`, `kid` = UTC creation time."""

import os
import stat
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import jwt
from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric import rsa
from jwt.algorithms import RSAAlgorithm

from core.domain.errors import CoreError

KID_FORMAT = "%Y%m%dT%H%M%SZ"
RSA_KEY_SIZE = 2048
RSA_PUBLIC_EXPONENT = 65537
DEFAULT_KEEP = 2
# WATCH: 0644 chỉ vì container chạy uid khác chủ file trên host (mount :ro). Dev only; staging đặt
# HUB_CORE_STRICT_KEY_PERMISSIONS=true và `load_keyring` từ chối file như vậy.
KEY_FILE_MODE = 0o644
NOT_THE_OWNER = stat.S_IRWXG | stat.S_IRWXO


class KeyringError(CoreError):
    """The key directory cannot provide a signing key."""


@dataclass(frozen=True, slots=True, kw_only=True)
class Keyring:
    signing_kid: str
    private_keys: dict[str, rsa.RSAPrivateKey]


def load_keyring(directory: Path, *, strict_permissions: bool) -> Keyring:
    """Load every `*.pem` in `directory`; the newest `kid` signs.

    Args:
        directory: Folder with the `<kid>.pem` files.
        strict_permissions: Refuse a key file that anyone but its owner can access.

    Raises:
        KeyringError: no keys, a file that is not an RSA private key, or (when strict) one that
            group or others can access.
    """
    files = sorted(directory.glob("*.pem")) if directory.is_dir() else []
    if not files:
        message = f"no signing keys in {directory}; run `ensure-keys` first"
        raise KeyringError(message)
    if strict_permissions:
        for path in files:
            _require_private(path)
    keys = {path.stem: _read_private_key(path) for path in files}
    # LEARN: kid là thời gian UTC dạng cố định nên so sánh chuỗi cũng là so sánh thời gian.
    return Keyring(signing_kid=max(keys), private_keys=keys)


def _require_private(path: Path) -> None:
    # LEARN: ai đọc được khoá này thì tự ký được token của mọi user, nên dừng hẳn thay vì cảnh báo.
    # JAVA≈: sshd từ chối host key "UNPROTECTED PRIVATE KEY FILE".
    try:
        mode = stat.S_IMODE(path.stat().st_mode)
    except OSError as err:
        message = f"cannot read signing key {path.name}"
        raise KeyringError(message) from err
    if mode & NOT_THE_OWNER:
        message = (
            f"signing key {path.name} has mode {mode:04o}, so other accounts can access it; "
            "run `chmod 0400` on it and make the user core runs as its owner"
        )
        raise KeyringError(message)


def _read_private_key(path: Path) -> rsa.RSAPrivateKey:
    try:
        key = serialization.load_pem_private_key(path.read_bytes(), password=None)
    except (ValueError, TypeError, OSError) as err:
        message = f"cannot read signing key {path.name}"
        raise KeyringError(message) from err
    if not isinstance(key, rsa.RSAPrivateKey):
        message = f"signing key {path.name} is not an RSA key"
        raise KeyringError(message)
    return key


def public_jwks(keyring: Keyring) -> dict[str, Any]:
    """The JWKS document: public halves only, with `kid`, `use` and `alg`."""
    keys = []
    for kid, private in sorted(keyring.private_keys.items()):
        jwk = RSAAlgorithm.to_jwk(private.public_key(), as_dict=True)
        keys.append({**jwk, "kid": kid, "use": "sig", "alg": "RS256"})
    return {"keys": keys}


def static_key_source_keys(keyring: Keyring) -> dict[str, jwt.PyJWK]:
    """Public keys in the shape `StaticKeySource` wants, so `core` never calls its own JWKS."""
    return {key["kid"]: jwt.PyJWK(key) for key in public_jwks(keyring)["keys"]}


def rotate(directory: Path, *, keep: int = DEFAULT_KEEP, now: datetime | None = None) -> str:
    """Create a new key and delete all but the `keep` newest.

    Returns:
        The `kid` of the new key.
    """
    now = now or datetime.now(tz=UTC)
    kid = now.strftime(KID_FORMAT)
    directory.mkdir(parents=True, exist_ok=True)
    key = rsa.generate_private_key(public_exponent=RSA_PUBLIC_EXPONENT, key_size=RSA_KEY_SIZE)
    pem = key.private_bytes(
        serialization.Encoding.PEM,
        serialization.PrivateFormat.PKCS8,
        serialization.NoEncryption(),
    )
    path = directory / f"{kid}.pem"
    # WATCH: mở với mode ngay lúc tạo, không chmod sau, để key không có lúc nào ai cũng đọc được.
    try:
        fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, KEY_FILE_MODE)
    except FileExistsError as err:
        # WATCH: kid chính xác đến giây; hai lần xoay trong cùng một giây thì đụng tên file.
        message = f"a key with kid {kid} already exists; wait a second and rotate again"
        raise KeyringError(message) from err
    with os.fdopen(fd, "wb") as file:
        file.write(pem)
    for old in sorted(directory.glob("*.pem"))[:-keep]:
        old.unlink()
    return kid
