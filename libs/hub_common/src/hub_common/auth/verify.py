"""Check a bearer token without calling `core`."""

from datetime import UTC, datetime
from typing import Any

import jwt

from hub_common.auth.claims import ALGORITHM, AUDIENCE, LEEWAY_SECONDS, TokenClaims
from hub_common.auth.errors import InvalidToken
from hub_common.auth.keys import KeySource

REQUIRED_CLAIMS = ["exp", "iat", "iss", "aud", "sub", "jti", "scope"]


async def verify_token(
    token: str, *, keys: KeySource, issuer: str, audience: str = AUDIENCE
) -> TokenClaims:
    """Verify signature, expiry, issuer and audience; return the claims we use.

    Raises:
        InvalidToken: for any problem, with a message that is safe to show.
    """
    kid = _read_kid(token)
    key = await keys.get_key(kid)
    try:
        # WATCH: `algorithms` cố định; không bao giờ lấy từ header của token (chặn alg confusion).
        payload = jwt.decode(
            token,
            key.key,
            algorithms=[ALGORITHM],
            audience=audience,
            issuer=issuer,
            leeway=LEEWAY_SECONDS,
            options={"require": REQUIRED_CLAIMS},
        )
    except jwt.PyJWTError as err:
        raise InvalidToken() from err
    return _to_claims(payload)


def _read_kid(token: str) -> str:
    try:
        header = jwt.get_unverified_header(token)
    except jwt.PyJWTError as err:
        raise InvalidToken() from err
    kid = header.get("kid")
    if header.get("alg") != ALGORITHM or not isinstance(kid, str) or not kid:
        raise InvalidToken()
    return kid


def _to_claims(payload: dict[str, Any]) -> TokenClaims:
    scope = payload["scope"]
    if not isinstance(scope, str) or not all(isinstance(payload[n], str) for n in ("sub", "jti")):
        raise InvalidToken()
    return TokenClaims(
        subject=payload["sub"],
        scopes=frozenset(scope.split()),
        token_id=payload["jti"],
        issued_at=datetime.fromtimestamp(payload["iat"], UTC),
        expires_at=datetime.fromtimestamp(payload["exp"], UTC),
    )
