"""Login, JWKS and `/v1/me` over HTTP against a real Postgres."""

import jwt
import pytest
from core_api import ISSUER, PASSWORD, Api
from sqlalchemy import text

from hub_common.auth import AUDIENCE, StaticKeySource, verify_token
from hub_common.auth.keys import parse_rsa_keys

pytestmark = pytest.mark.integration

LOGIN = "/v1/auth/login"
REFRESH_COOKIE_PATH = "/api/core/v1/auth"
ACCESS_TOKEN_SECONDS = 900
REFRESH_TOKEN_SECONDS = 604800


async def log_in(api: Api, password: str = PASSWORD, username: str = "khanh") -> dict[str, str]:
    response = await api.client.post(LOGIN, json={"username": username, "password": password})
    assert response.status_code == 200, response.text
    return response.json()  # type: ignore[no-any-return]


async def test_login_returns_a_bearer_access_token(api: Api) -> None:
    await api.add_user()

    response = await api.client.post(LOGIN, json={"username": "khanh", "password": PASSWORD})

    assert response.status_code == 200
    body = response.json()
    assert body["token_type"] == "Bearer"
    assert body["expires_in"] == ACCESS_TOKEN_SECONDS
    assert response.headers["cache-control"] == "no-store"


async def test_login_sets_strict_httponly_refresh_cookie(api: Api) -> None:
    await api.add_user()

    response = await api.client.post(LOGIN, json={"username": "khanh", "password": PASSWORD})

    cookie = response.headers["set-cookie"]
    assert cookie.startswith("hub_refresh=")
    for part in (
        "HttpOnly",
        "Secure",
        "SameSite=Strict",
        f"Path={REFRESH_COOKIE_PATH}",
        f"Max-Age={REFRESH_TOKEN_SECONDS}",
    ):
        assert part in cookie


async def test_access_token_verifies_with_published_jwks(api: Api) -> None:
    await api.add_user()
    token = (await log_in(api))["access_token"]
    jwks = (await api.client.get("/.well-known/jwks.json")).json()

    claims = await verify_token(token, keys=StaticKeySource(parse_rsa_keys(jwks)), issuer=ISSUER)

    assert claims.scopes == {"hub:read"}
    assert (claims.expires_at - claims.issued_at).total_seconds() == ACCESS_TOKEN_SECONDS
    raw = jwt.decode(token, options={"verify_signature": False})
    assert raw["aud"] == AUDIENCE
    assert raw["iss"] == ISSUER


async def test_wrong_password_and_unknown_user_look_identical(api: Api) -> None:
    await api.add_user()

    wrong = await api.client.post(LOGIN, json={"username": "khanh", "password": "nope"})
    unknown = await api.client.post(LOGIN, json={"username": "nobody", "password": "nope"})

    assert wrong.status_code == unknown.status_code == 401
    assert wrong.headers["content-type"] == "application/problem+json"
    for response in (wrong, unknown):
        body = response.json()
        assert body["type"] == "urn:hub:problem:invalid-credentials"
        assert body["detail"] == "Invalid username or password"
    assert "set-cookie" not in wrong.headers
    assert wrong.headers["cache-control"] == unknown.headers["cache-control"] == "no-store"


async def test_login_attempts_are_written_to_the_audit_log(api: Api) -> None:
    await api.add_user()
    await log_in(api)
    await api.client.post(LOGIN, json={"username": "khanh", "password": "nope"})

    async with api.engine.connect() as conn:
        rows = (
            await conn.execute(
                text("SELECT action, actor, ip::text FROM core.audit_log ORDER BY id")
            )
        ).all()

    assert [(row[0], row[1]) for row in rows] == [
        ("login_succeeded", "khanh"),
        ("login_failed", "khanh"),
    ]
    assert rows[0][2] is not None


async def test_me_requires_hub_read_scope(api: Api) -> None:
    await api.add_user("reader", ("hub:read",))
    await api.add_user("nobody-scope", ())
    reader = (await log_in(api, username="reader"))["access_token"]
    scopeless = (await log_in(api, username="nobody-scope"))["access_token"]

    ok = await api.client.get("/v1/me", headers={"Authorization": f"Bearer {reader}"})
    forbidden = await api.client.get("/v1/me", headers={"Authorization": f"Bearer {scopeless}"})
    anonymous = await api.client.get("/v1/me")

    assert ok.status_code == 200
    assert ok.json() == {"sub": ok.json()["sub"], "username": "reader", "scopes": ["hub:read"]}
    assert forbidden.status_code == 403
    assert anonymous.status_code == 401


@pytest.mark.parametrize(
    ("username", "password"), [("u" * 129, "x"), ("khanh", "p" * 1025), ("", "x"), ("khanh", "")]
)
async def test_login_body_out_of_bounds_is_422(api: Api, username: str, password: str) -> None:
    response = await api.client.post(LOGIN, json={"username": username, "password": password})

    assert response.status_code == 422


async def test_openid_configuration_points_to_internal_jwks(api: Api) -> None:
    response = await api.client.get("/.well-known/openid-configuration")

    assert response.status_code == 200
    body = response.json()
    assert body["issuer"] == ISSUER
    assert body["jwks_uri"] == "http://core:8000/.well-known/jwks.json"
    assert body["id_token_signing_alg_values_supported"] == ["RS256"]
    assert body["token_endpoint"] == f"{ISSUER}/v1/auth/login"
