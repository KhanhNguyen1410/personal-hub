"""2FA over HTTP: the login, the Security page's endpoints, and their races."""

import asyncio
import re
from collections.abc import AsyncIterator
from pathlib import Path

import pytest
from core_api import PASSWORD, Api, Authenticator
from core_app import build_api
from httpx import Response
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncEngine

from hub_common.db import DatabaseSettings

pytestmark = pytest.mark.integration

LOGIN = "/v1/auth/login"
MFA = "/v1/auth/2fa"


@pytest.fixture
async def strict(
    engine: AsyncEngine, migrated_database: DatabaseSettings, tmp_path: Path
) -> AsyncIterator[Api]:
    """A server that requires 2FA, like staging."""
    async with build_api(engine, migrated_database, tmp_path, mfa_required=True) as built:
        yield built


async def post_login(api: Api, code: str | None = None, password: str = PASSWORD) -> Response:
    body = {"username": "khanh", "password": password}
    return await api.client.post(LOGIN, json=body | ({"code": code} if code else {}))


async def bearer(api: Api, code: str) -> dict[str, str]:
    response = await post_login(api, code)
    assert response.status_code == 200, response.text
    return {"Authorization": f"Bearer {response.json()['access_token']}"}


def slug(response: Response) -> str:
    return str(response.json()["type"]).removeprefix("urn:hub:problem:")


def refresh_cookie(response: Response) -> dict[str, str]:
    match = re.match(r"hub_refresh=([^;]*)", response.headers["set-cookie"])
    assert match
    return {"Cookie": f"hub_refresh={match.group(1)}"}


@pytest.fixture
async def phone(strict: Api) -> Authenticator:
    await strict.add_user()
    return await strict.enroll()


@pytest.mark.usefixtures("phone")
async def test_login_without_a_code_says_a_code_is_needed(strict: Api) -> None:
    response = await post_login(strict)

    assert (response.status_code, slug(response)) == (401, "mfa-required")
    assert "set-cookie" not in response.headers
    assert response.headers["cache-control"] == "no-store"


async def test_login_with_a_code_opens_a_session(strict: Api, phone: Authenticator) -> None:
    response = await post_login(strict, phone.code())

    assert response.status_code == 200
    assert response.json()["access_token"]
    refreshed = await strict.client.post("/v1/auth/refresh", headers=refresh_cookie(response))
    assert refreshed.status_code == 200


async def test_wrong_password_answer_is_the_same_with_and_without_2fa(
    strict: Api, phone: Authenticator
) -> None:
    await strict.add_user("plain")

    wrong = await post_login(strict, phone.code(), password="nope")
    unenrolled = await strict.client.post(LOGIN, json={"username": "plain", "password": "nope"})

    for response in (wrong, unenrolled):
        assert (response.status_code, slug(response)) == (401, "invalid-credentials")
        assert response.json()["detail"] == "Invalid username or password"


async def test_same_code_sent_twice_in_parallel_has_exactly_one_winner(
    strict: Api, phone: Authenticator
) -> None:
    code = phone.code()

    results = await asyncio.gather(post_login(strict, code), post_login(strict, code))

    assert sorted(r.status_code for r in results) == [200, 401]
    assert slug(next(r for r in results if r.status_code == 401)) == "invalid-mfa-code"


async def test_same_recovery_code_in_parallel_has_exactly_one_winner(
    strict: Api, phone: Authenticator
) -> None:
    code = phone.recovery_codes[0]

    results = await asyncio.gather(post_login(strict, code), post_login(strict, code))

    assert sorted(r.status_code for r in results) == [200, 401]


async def test_user_without_a_device_is_refused_and_told_why(strict: Api) -> None:
    await strict.add_user()

    response = await post_login(strict)

    assert (response.status_code, slug(response)) == (403, "mfa-enrollment-required")
    assert "set-cookie" not in response.headers


async def test_session_from_before_2fa_became_mandatory_cannot_refresh(
    api: Api, engine: AsyncEngine, migrated_database: DatabaseSettings, tmp_path: Path
) -> None:
    await api.add_user()
    old = await post_login(api)
    folder = tmp_path / "strict"
    folder.mkdir()

    async with build_api(engine, migrated_database, folder, mfa_required=True) as strict:
        response = await strict.client.post("/v1/auth/refresh", headers=refresh_cookie(old))

    assert response.status_code == 401


async def test_lost_encryption_key_refuses_the_login(
    api: Api, engine: AsyncEngine, migrated_database: DatabaseSettings, tmp_path: Path
) -> None:
    await api.add_user()
    phone = await api.enroll()
    folder = tmp_path / "keyless"
    folder.mkdir()

    async with build_api(engine, migrated_database, folder, mfa_key=None) as keyless:
        response = await post_login(keyless, phone.code())

    assert (response.status_code, slug(response)) == (503, "mfa-unavailable")


async def test_overlong_code_is_422(strict: Api) -> None:
    assert (await post_login(strict, "1" * 65)).status_code == 422


async def test_status_shows_the_device_but_no_secret(strict: Api, phone: Authenticator) -> None:
    headers = await bearer(strict, phone.recovery_codes[0])

    response = await strict.client.get(MFA, headers=headers)

    body = response.json()
    assert (body["enabled"], body["required"], body["recovery_codes_left"]) == (True, True, 9)
    assert response.headers["cache-control"] == "no-store"
    assert phone.secret not in response.text


async def test_status_without_a_device(api: Api) -> None:
    await api.add_user()
    headers = {"Authorization": f"Bearer {(await post_login(api)).json()['access_token']}"}

    body = (await api.client.get(MFA, headers=headers)).json()

    assert body == {
        "enabled": False,
        "required": False,
        "confirmed_at": None,
        "recovery_codes_left": 0,
    }


async def test_changing_the_device_moves_the_login_to_the_new_one(
    strict: Api, phone: Authenticator
) -> None:
    first_login = await post_login(strict, phone.recovery_codes[0])
    headers = {"Authorization": f"Bearer {first_login.json()['access_token']}"}

    started = await strict.client.post(
        f"{MFA}/device", headers=headers, json={"password": PASSWORD, "code": phone.code()}
    )
    assert started.status_code == 200, started.text
    assert started.headers["cache-control"] == "no-store"
    assert started.json()["qr"].startswith("data:image/svg+xml")
    new_phone = Authenticator(started.json()["secret"], [])
    confirmed = await strict.client.post(
        f"{MFA}/device/confirm", headers=headers, json={"code": new_phone.code()}
    )

    assert confirmed.status_code == 200, confirmed.text
    codes = confirmed.json()["recovery_codes"]
    assert len(codes) == 10
    # Every earlier session is over, and only the new phone and the new codes work.
    old_session = refresh_cookie(first_login)
    refused = await strict.client.post("/v1/auth/refresh", headers=old_session)
    assert refused.status_code == 401
    assert (await post_login(strict, phone.code(1))).status_code == 401
    assert (await post_login(strict, new_phone.code(1))).status_code == 200
    assert (await post_login(strict, codes[0])).status_code == 200


@pytest.mark.parametrize("path", ["device", "recovery-codes"])
async def test_sensitive_changes_ask_for_password_and_code(
    strict: Api, phone: Authenticator, path: str
) -> None:
    headers = await bearer(strict, phone.recovery_codes[0])

    wrong_password = await strict.client.post(
        f"{MFA}/{path}", headers=headers, json={"password": "nope", "code": phone.code()}
    )
    wrong_code = await strict.client.post(
        f"{MFA}/{path}", headers=headers, json={"password": PASSWORD, "code": "nope"}
    )

    for response in (wrong_password, wrong_code):
        # 403, not 401: the Hub would treat 401 as a lost session and send the guess again.
        assert (response.status_code, slug(response)) == (403, "reauthentication-failed")


async def test_new_recovery_codes_replace_the_old_ones(strict: Api, phone: Authenticator) -> None:
    headers = await bearer(strict, phone.recovery_codes[0])

    response = await strict.client.post(
        f"{MFA}/recovery-codes", headers=headers, json={"password": PASSWORD, "code": phone.code()}
    )

    assert response.status_code == 200
    assert (await post_login(strict, phone.recovery_codes[1])).status_code == 401
    assert (await post_login(strict, response.json()["recovery_codes"][0])).status_code == 200


async def test_first_device_cannot_be_enrolled_from_the_web(api: Api) -> None:
    await api.add_user()
    headers = {"Authorization": f"Bearer {(await post_login(api)).json()['access_token']}"}

    response = await api.client.post(
        f"{MFA}/device", headers=headers, json={"password": PASSWORD, "code": "123456"}
    )

    assert (response.status_code, slug(response)) == (409, "mfa-not-enrolled")


async def test_confirming_with_a_wrong_code_or_without_a_setup(
    strict: Api, phone: Authenticator
) -> None:
    headers = await bearer(strict, phone.recovery_codes[0])
    confirm = f"{MFA}/device/confirm"

    nothing = await strict.client.post(confirm, headers=headers, json={"code": "123456"})
    await strict.client.post(
        f"{MFA}/device", headers=headers, json={"password": PASSWORD, "code": phone.code()}
    )
    wrong = await strict.client.post(confirm, headers=headers, json={"code": "nope"})

    assert (nothing.status_code, slug(nothing)) == (409, "mfa-setup-expired")
    assert (wrong.status_code, slug(wrong)) == (422, "setup-code-rejected")


@pytest.mark.parametrize(
    ("method", "path"),
    [("GET", ""), ("POST", "/device"), ("POST", "/device/confirm"), ("POST", "/recovery-codes")],
)
async def test_endpoints_need_a_login(strict: Api, method: str, path: str) -> None:
    body = {"password": PASSWORD, "code": "123456"} if method == "POST" else None

    assert (await strict.client.request(method, MFA + path, json=body)).status_code == 401


async def test_codes_and_secrets_are_not_audited(strict: Api, phone: Authenticator) -> None:
    code = phone.code()
    await post_login(strict, code)
    await post_login(strict, phone.recovery_codes[0])
    await post_login(strict, "654321")

    async with strict.engine.connect() as conn:
        rows = (await conn.execute(text("SELECT audit_log::text FROM core.audit_log"))).scalars()
        log = "\n".join(rows)

    assert "login_mfa_failed" in log
    assert '"factor": "totp"' in log.replace('""', '"')
    for secret in ("654321", code, phone.recovery_codes[0], phone.secret, PASSWORD):
        assert secret not in log
