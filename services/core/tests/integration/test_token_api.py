"""`POST /v1/auth/token` (client credentials) over HTTP against a real Postgres."""

import jwt
import pytest
from core_api import CLIENT_SECRET, ISSUER, Api
from sqlalchemy import text

from hub_common.auth import StaticKeySource, verify_token
from hub_common.auth.keys import parse_rsa_keys

pytestmark = pytest.mark.integration

TOKEN = "/v1/auth/token"
BOT_SCOPES = ("approval:read", "approval:decide")


def form(
    client_id: str = "telegram-bot", secret: str = CLIENT_SECRET, **extra: str
) -> dict[str, str]:
    return {
        "grant_type": "client_credentials",
        "client_id": client_id,
        "client_secret": secret,
        **extra,
    }


async def test_client_credentials_returns_token_with_requested_scope(api: Api) -> None:
    await api.add_client("telegram-bot", BOT_SCOPES)

    response = await api.client.post(TOKEN, data=form(scope="approval:read"))

    assert response.status_code == 200, response.text
    body = response.json()
    assert body["token_type"] == "Bearer"
    assert body["expires_in"] == 900
    assert body["scope"] == "approval:read"
    assert response.headers["cache-control"] == "no-store"
    jwks = (await api.client.get("/.well-known/jwks.json")).json()
    claims = await verify_token(
        body["access_token"], keys=StaticKeySource(parse_rsa_keys(jwks)), issuer=ISSUER
    )
    assert claims.scopes == {"approval:read"}


async def test_no_scope_parameter_grants_every_allowed_scope(api: Api) -> None:
    await api.add_client("telegram-bot", BOT_SCOPES)

    response = await api.client.post(TOKEN, data=form())

    assert response.json()["scope"] == "approval:decide approval:read"


async def test_wrong_secret_is_401_invalid_client(api: Api) -> None:
    await api.add_client("telegram-bot", BOT_SCOPES)

    response = await api.client.post(TOKEN, data=form(secret="wrong"))

    assert response.status_code == 401
    assert response.headers["content-type"] == "application/problem+json"
    body = response.json()
    assert body["type"] == "urn:hub:problem:invalid-client"
    assert body["error"] == "invalid_client"
    assert response.headers["cache-control"] == "no-store"
    assert api.notifier.events == [("service_token_denied", "warning")]


async def test_unknown_client_is_401_same_body_as_wrong_secret(api: Api) -> None:
    await api.add_client("telegram-bot", BOT_SCOPES)

    wrong = await api.client.post(TOKEN, data=form(secret="wrong"))
    unknown = await api.client.post(TOKEN, data=form(client_id="ghost"))

    assert wrong.status_code == unknown.status_code == 401
    ignored = {"request_id"}
    assert {k: v for k, v in wrong.json().items() if k not in ignored} == {
        k: v for k, v in unknown.json().items() if k not in ignored
    }


async def test_disabled_client_is_401(api: Api) -> None:
    await api.add_client("telegram-bot", BOT_SCOPES)
    async with api.engine.begin() as conn:
        await conn.execute(text("UPDATE core.service_clients SET disabled_at = now()"))

    response = await api.client.post(TOKEN, data=form())

    assert response.status_code == 401
    assert response.json()["error"] == "invalid_client"


async def test_scope_not_allowed_is_400_invalid_scope(api: Api) -> None:
    await api.add_client("telegram-bot", BOT_SCOPES)

    response = await api.client.post(TOKEN, data=form(scope="approval:read hub:read"))

    assert response.status_code == 400
    body = response.json()
    assert body["type"] == "urn:hub:problem:invalid-scope"
    assert body["error"] == "invalid_scope"


async def test_password_grant_is_400_unsupported_grant_type(api: Api) -> None:
    await api.add_client("telegram-bot", BOT_SCOPES)

    response = await api.client.post(TOKEN, data=form(grant_type="password"))

    assert response.status_code == 400
    body = response.json()
    assert body["type"] == "urn:hub:problem:unsupported-grant-type"
    assert body["error"] == "unsupported_grant_type"


@pytest.mark.parametrize(
    "body",
    [
        b"client_id=telegram-bot&client_secret=x",  # no grant_type
        b"grant_type=client_credentials&grant_type=client_credentials",  # repeated parameter
        b"grant_type=client_credentials&" + b"x=1&" * 64,  # too many fields
    ],
)
async def test_malformed_form_is_400_invalid_request(api: Api, body: bytes) -> None:
    response = await api.client.post(
        TOKEN, content=body, headers={"Content-Type": "application/x-www-form-urlencoded"}
    )

    assert response.status_code == 400
    assert response.json()["error"] == "invalid_request"


async def test_json_body_is_400_invalid_request(api: Api) -> None:
    response = await api.client.post(TOKEN, json=form())

    assert response.status_code == 400
    assert response.json()["error"] == "invalid_request"


async def test_service_token_sub_is_client_prefixed(api: Api) -> None:
    await api.add_client("telegram-bot", BOT_SCOPES)

    token = (await api.client.post(TOKEN, data=form())).json()["access_token"]

    claims = jwt.decode(token, options={"verify_signature": False})
    assert claims["sub"] == "client:telegram-bot"
    assert claims["aud"] == "hub-api"


async def test_service_token_cannot_call_user_only_endpoint(api: Api) -> None:
    await api.add_client("telegram-bot", BOT_SCOPES)
    token = (await api.client.post(TOKEN, data=form())).json()["access_token"]

    response = await api.client.get("/v1/me", headers={"Authorization": f"Bearer {token}"})

    assert response.status_code == 403


async def test_denied_request_is_audited_without_the_secret(api: Api) -> None:
    await api.add_client("telegram-bot", BOT_SCOPES)

    await api.client.post(TOKEN, data=form(secret="wrong-secret-value"))

    async with api.engine.connect() as conn:
        rows = (
            await conn.execute(text("SELECT action, actor, details::text FROM core.audit_log"))
        ).all()
    assert [(row[0], row[1]) for row in rows] == [("service_token_denied", "client:telegram-bot")]
    assert "wrong-secret-value" not in rows[0][2]
