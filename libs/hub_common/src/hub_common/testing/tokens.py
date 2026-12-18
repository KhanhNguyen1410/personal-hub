"""Build access tokens, and deliberately broken ones, for tests of the auth code."""

import base64
import hashlib
import hmac
import json
import uuid
from datetime import UTC, datetime, timedelta
from typing import Any

import jwt
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import padding, rsa
from jwt.algorithms import RSAAlgorithm

from hub_common.auth.keys import StaticKeySource

RSA_KEY_SIZE = 2048
RSA_PUBLIC_EXPONENT = 65537
DEFAULT_ISSUER = "https://test/api/core"
DEFAULT_TTL = timedelta(minutes=15)


def _b64(data: bytes) -> bytes:
    return base64.urlsafe_b64encode(data).rstrip(b"=")


def _json_b64(value: dict[str, Any]) -> bytes:
    return _b64(json.dumps(value, separators=(",", ":")).encode())


class TokenFactory:
    """Signs tokens like `core` does, with keys that can be rotated."""

    def __init__(self, issuer: str = DEFAULT_ISSUER) -> None:
        self.issuer = issuer
        self._keys: dict[str, rsa.RSAPrivateKey] = {}
        self.current_kid = ""
        self.rotate()

    def rotate(self) -> None:
        """Add a new signing key and keep the old ones, as the real rotation does."""
        kid = f"key-{len(self._keys) + 1}"
        self._keys[kid] = rsa.generate_private_key(
            public_exponent=RSA_PUBLIC_EXPONENT, key_size=RSA_KEY_SIZE
        )
        self.current_kid = kid

    def payload(
        self,
        *,
        subject: str = "user-1",
        scopes: tuple[str, ...] = ("hub:read",),
        ttl: timedelta = DEFAULT_TTL,
        **overrides: Any,
    ) -> dict[str, Any]:
        """A valid payload; an override of `None` removes that claim."""
        now = datetime.now(UTC)
        payload: dict[str, Any] = {
            "iss": self.issuer,
            "aud": "hub-api",
            "sub": subject,
            "jti": str(uuid.uuid4()),
            "iat": int(now.timestamp()),
            "exp": int((now + ttl).timestamp()),
            "scope": " ".join(scopes),
        }
        payload.update(overrides)
        return {name: value for name, value in payload.items() if value is not None}

    def issue(
        self,
        *,
        subject: str = "user-1",
        scopes: tuple[str, ...] = ("hub:read",),
        ttl: timedelta = DEFAULT_TTL,
        **overrides: Any,
    ) -> str:
        payload = self.payload(subject=subject, scopes=scopes, ttl=ttl, **overrides)
        return jwt.encode(
            payload,
            self._keys[self.current_kid],
            algorithm="RS256",
            headers={"kid": self.current_kid},
        )

    def sign_raw(
        self,
        header: dict[str, Any],
        payload: dict[str, Any],
        key: rsa.RSAPrivateKey | bytes | None = None,
    ) -> str:
        """Sign any header/payload by hand, because PyJWT refuses to build the poisoned ones.

        Args:
            header: JOSE header as given (`alg` decides how the signature is made).
            payload: Claims as given.
            key: RSA private key for RS256 (default: current key), secret bytes for HS256,
                ignored for `none`.
        """
        signing_input = _json_b64(header) + b"." + _json_b64(payload)
        alg = header.get("alg")
        if alg == "none":
            signature = b""
        elif alg == "HS256":
            assert isinstance(key, bytes)
            signature = hmac.new(key, signing_input, hashlib.sha256).digest()
        else:
            private = key if isinstance(key, rsa.RSAPrivateKey) else self._keys[self.current_kid]
            signature = private.sign(signing_input, padding.PKCS1v15(), hashes.SHA256())
        return (signing_input + b"." + _b64(signature)).decode()

    def public_pem(self) -> bytes:
        """The current public key as PEM: the secret an alg-confusion attacker would use."""
        return (
            self._keys[self.current_kid]
            .public_key()
            .public_bytes(
                serialization.Encoding.PEM, serialization.PublicFormat.SubjectPublicKeyInfo
            )
        )

    def jwks(self) -> dict[str, Any]:
        keys = []
        for kid, private in self._keys.items():
            jwk = RSAAlgorithm.to_jwk(private.public_key(), as_dict=True)
            keys.append({**jwk, "kid": kid, "use": "sig", "alg": "RS256"})
        return {"keys": keys}

    def key_source(self) -> StaticKeySource:
        return StaticKeySource({jwk["kid"]: jwt.PyJWK(jwk) for jwk in self.jwks()["keys"]})
