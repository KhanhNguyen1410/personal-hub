"""verify_token: the happy path and every forged token we know about."""

from collections.abc import Callable
from datetime import timedelta
from typing import Any

import pytest

from hub_common.auth import InvalidToken, verify_token
from hub_common.testing.tokens import DEFAULT_ISSUER as ISSUER
from hub_common.testing.tokens import TokenFactory


def _with_header(factory: TokenFactory, **changes: Any) -> str:
    header: dict[str, Any] = {"alg": "RS256", "typ": "JWT", "kid": factory.current_kid}
    return factory.sign_raw({**header, **changes}, factory.payload())


BAD_TOKENS: dict[str, Callable[[TokenFactory], str]] = {
    "expired_beyond_leeway": lambda f: f.issue(ttl=timedelta(seconds=-60)),
    "wrong_signature": lambda _: TokenFactory().issue(),  # same kid, different key
    "wrong_aud": lambda f: f.issue(aud="other-api"),
    "wrong_iss": lambda f: f.issue(iss="https://evil/api/core"),
    "missing_jti": lambda f: f.issue(jti=None),
    "missing_kid": lambda f: f.sign_raw({"alg": "RS256", "typ": "JWT"}, f.payload()),
    "unknown_kid": lambda f: _with_header(f, kid="nope"),
    "alg_none": lambda f: _with_header(f, alg="none"),
    "hs256_with_public_key": lambda f: f.sign_raw(
        {"alg": "HS256", "kid": f.current_kid}, f.payload(), f.public_pem()
    ),
    "scope_not_a_string": lambda f: f.issue(scope=["hub:read"]),
    "garbage": lambda _: "not.a.jwt",
}


async def test_accepts_valid_token(factory: TokenFactory) -> None:
    claims = await verify_token(
        factory.issue(subject="u-7", scopes=("hub:read", "hub:write")),
        keys=factory.key_source(),
        issuer=ISSUER,
    )

    assert claims.subject == "u-7"
    assert claims.scopes == frozenset({"hub:read", "hub:write"})
    assert claims.expires_at > claims.issued_at
    assert claims.expires_at.tzinfo is not None


async def test_accepts_token_expired_within_leeway(factory: TokenFactory) -> None:
    token = factory.issue(ttl=timedelta(seconds=-5))

    claims = await verify_token(token, keys=factory.key_source(), issuer=ISSUER)

    assert claims.subject == "user-1"


@pytest.mark.parametrize("case", list(BAD_TOKENS))
async def test_rejects_bad_token(factory: TokenFactory, case: str) -> None:
    with pytest.raises(InvalidToken):
        await verify_token(BAD_TOKENS[case](factory), keys=factory.key_source(), issuer=ISSUER)


async def test_tokens_from_old_and_new_key_both_verify_after_rotation(
    factory: TokenFactory,
) -> None:
    old = factory.issue()
    factory.rotate()
    new = factory.issue()

    for token in (old, new):
        claims = await verify_token(token, keys=factory.key_source(), issuer=ISSUER)
        assert claims.subject == "user-1"
