"""Refresh rotation, reuse detection, logout and the Origin check, over HTTP on real Postgres."""

import re
import uuid
from datetime import UTC, datetime, timedelta

import pytest
from core_api import ORIGIN, PASSWORD, Api
from httpx import Response
from sqlalchemy import update

from core.adapters.db.refresh_tokens import SqlRefreshTokenRepository
from core.adapters.db.tables import refresh_tokens
from core.adapters.db.users import SqlUserRepository
from core.application.login import hash_refresh_token
from core.application.refresh import REUSE_GRACE
from core.domain.users import RefreshRecord

pytestmark = pytest.mark.integration

LOGIN = "/v1/auth/login"
REFRESH = "/v1/auth/refresh"
LOGOUT = "/v1/auth/logout"
LOGOUT_ALL = "/v1/auth/logout-all"
COOKIE_PATH = "Path=/api/core/v1/auth"


def cookie_of(response: Response) -> str:
    match = re.match(r"hub_refresh=([^;]*)", response.headers["set-cookie"])
    assert match
    return match.group(1)


async def login(api: Api) -> Response:
    response = await api.client.post(LOGIN, json={"username": "khanh", "password": PASSWORD})
    assert response.status_code == 200, response.text
    return response


async def refresh(api: Api, token: str) -> Response:
    return await api.client.post(REFRESH, headers={"Cookie": f"hub_refresh={token}"})


async def test_refresh_rotates_token_and_old_one_stops_working(api: Api) -> None:
    await api.add_user()
    first = cookie_of(await login(api))

    rotated = await refresh(api, first)

    assert rotated.status_code == 200
    assert rotated.json()["token_type"] == "Bearer"
    assert cookie_of(rotated) != first
    assert "Max-Age=604800" in rotated.headers["set-cookie"]
    assert (await refresh(api, cookie_of(rotated))).status_code == 200


async def age_used_token(api: Api, token: str) -> None:
    """Move `used_at` past the reuse grace window, as if the rotation happened long ago."""
    async with api.engine.begin() as conn:
        await conn.execute(
            update(refresh_tokens)
            .where(refresh_tokens.c.token_hash == hash_refresh_token(token))
            .values(used_at=datetime.now(UTC) - REUSE_GRACE - timedelta(seconds=1))
        )


async def test_reusing_rotated_token_inside_grace_is_rejected_but_family_survives(
    api: Api,
) -> None:
    await api.add_user()
    first = cookie_of(await login(api))
    second = cookie_of(await refresh(api, first))

    assert (await refresh(api, first)).status_code == 401
    assert (await refresh(api, second)).status_code == 200
    assert [e for e in api.notifier.events if e[0] == "refresh_token_reused"] == []


async def test_reusing_rotated_token_revokes_whole_family(api: Api) -> None:
    await api.add_user()
    first = cookie_of(await login(api))
    second = cookie_of(await refresh(api, first))
    await age_used_token(api, first)

    assert (await refresh(api, first)).status_code == 401  # reuse
    assert (await refresh(api, second)).status_code == 401  # the newest token died too
    alerts = [e for e in api.notifier.events if e[0] != "login_from_new_ip"]
    assert alerts == [("refresh_token_reused", "critical")]


async def test_reuse_response_is_indistinguishable_from_invalid_token(api: Api) -> None:
    await api.add_user()
    first = cookie_of(await login(api))
    await refresh(api, first)
    await age_used_token(api, first)

    reused = await refresh(api, first)
    garbage = await refresh(api, "not-a-token")

    assert reused.status_code == garbage.status_code == 401
    for response in (reused, garbage):
        body = response.json()
        assert body["type"] == "urn:hub:problem:invalid-refresh-token"
        assert body["detail"] == "Invalid refresh token"
        assert "Max-Age=0" in response.headers["set-cookie"]
        assert COOKIE_PATH in response.headers["set-cookie"]


async def test_missing_cookie_is_401(api: Api) -> None:
    response = await api.client.post(REFRESH)

    assert response.status_code == 401
    assert response.json()["type"] == "urn:hub:problem:invalid-refresh-token"


async def test_logout_all_rejects_every_existing_refresh_token(api: Api) -> None:
    await api.add_user()
    first = await login(api)
    second_cookie = cookie_of(await login(api))
    bearer = {"Authorization": f"Bearer {first.json()['access_token']}"}

    response = await api.client.post(LOGOUT_ALL, headers=bearer)

    assert response.status_code == 204
    assert "Max-Age=0" in response.headers["set-cookie"]
    assert (await refresh(api, cookie_of(first))).status_code == 401
    assert (await refresh(api, second_cookie)).status_code == 401


async def test_login_after_logout_all_works_again(api: Api) -> None:
    await api.add_user()
    token = (await login(api)).json()["access_token"]
    await api.client.post(LOGOUT_ALL, headers={"Authorization": f"Bearer {token}"})

    fresh = cookie_of(await login(api))

    assert (await refresh(api, fresh)).status_code == 200


async def test_access_token_still_works_after_logout_all_until_it_expires(api: Api) -> None:
    # Spec 3.4: access tokens are not revoked; the delay is at most their 15 minutes.
    await api.add_user()
    token = (await login(api)).json()["access_token"]
    bearer = {"Authorization": f"Bearer {token}"}
    await api.client.post(LOGOUT_ALL, headers=bearer)

    assert (await api.client.get("/v1/me", headers=bearer)).status_code == 200


async def test_logout_all_requires_a_bearer_token(api: Api) -> None:
    assert (await api.client.post(LOGOUT_ALL)).status_code == 401


async def test_logout_clears_cookie_with_same_path_and_kills_the_family(api: Api) -> None:
    await api.add_user()
    token = cookie_of(await login(api))

    response = await api.client.post(LOGOUT, headers={"Cookie": f"hub_refresh={token}"})

    assert response.status_code == 204
    assert "Max-Age=0" in response.headers["set-cookie"]
    assert COOKIE_PATH in response.headers["set-cookie"]
    assert (await refresh(api, token)).status_code == 401


async def test_logout_without_cookie_still_succeeds(api: Api) -> None:
    assert (await api.client.post(LOGOUT)).status_code == 204


async def test_expired_refresh_token_is_rejected(api: Api) -> None:
    await api.add_user()
    user = await SqlUserRepository(api.engine).get_by_username("khanh")
    assert user is not None
    now = datetime.now(UTC)
    await SqlRefreshTokenRepository(api.engine).add(
        RefreshRecord(
            id=uuid.uuid4(),
            family_id=uuid.uuid4(),
            user_id=user.id,
            token_hash=hash_refresh_token("old-token"),
            token_version=user.token_version,
            expires_at=now - timedelta(seconds=1),
            created_at=now - timedelta(days=8),
        )
    )

    assert (await refresh(api, "old-token")).status_code == 401
    assert api.notifier.events == []  # expired is not a reuse alarm


@pytest.mark.parametrize("path", [LOGIN, REFRESH, LOGOUT])
@pytest.mark.parametrize(
    "origin", [None, "https://evil.example", "https://hub.test.evil.example", "http://hub.test"]
)
async def test_cookie_endpoints_reject_foreign_origin(
    api: Api, path: str, origin: str | None
) -> None:
    headers = {"Origin": origin} if origin else {}
    request = api.client.build_request(
        "POST", path, json={"username": "khanh", "password": PASSWORD}, headers=headers
    )
    request.headers.pop("Origin", None)
    if origin:
        request.headers["Origin"] = origin

    response = await api.client.send(request)

    assert response.status_code == 403
    assert response.json()["type"] == "urn:hub:problem:origin-not-allowed"


async def test_own_origin_is_accepted(api: Api) -> None:
    await api.add_user()
    response = await api.client.post(
        LOGIN, json={"username": "khanh", "password": PASSWORD}, headers={"Origin": ORIGIN}
    )

    assert response.status_code == 200
