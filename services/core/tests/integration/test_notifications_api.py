"""`/v1/notifications` and the notifier fan-out, over HTTP on a real Postgres."""

import re
import time
import uuid
from collections.abc import AsyncIterator
from datetime import UTC, datetime, timedelta
from pathlib import Path

import pytest
from core_api import CLIENT_SECRET, PASSWORD, Api
from core_app import build_api
from sqlalchemy import update
from sqlalchemy.ext.asyncio import AsyncEngine

from core.adapters.db.tables import refresh_tokens
from core.application.login import hash_refresh_token
from core.application.refresh import REUSE_GRACE
from hub_common.db import DatabaseSettings

pytestmark = pytest.mark.integration

NOTIFICATIONS = "/v1/notifications"
# Nothing listens on the discard port: a dead telegram-bot.
DEAD_BOT_URL = "http://127.0.0.1:9"
NOTIFY_TIMEOUT_SECONDS = 3


async def user_token(api: Api, scopes: tuple[str, ...] = ("hub:read",)) -> str:
    await api.add_user(scopes=scopes)
    response = await api.client.post(
        "/v1/auth/login", json={"username": "khanh", "password": PASSWORD}
    )
    return str(response.json()["access_token"])


async def worker_token(api: Api) -> str:
    await api.add_client("learning-worker", ("notify:send",))
    form = {
        "grant_type": "client_credentials",
        "client_id": "learning-worker",
        "client_secret": CLIENT_SECRET,
    }
    return str((await api.client.post("/v1/auth/token", data=form)).json()["access_token"])


def bearer(token: str) -> dict[str, str]:
    return {"Authorization": f"Bearer {token}"}


async def post_notification(api: Api, token: str, **body: object) -> int:
    payload = {"event": "morning_plan", "title": "Kế hoạch sáng", "body": "2 task", **body}
    response = await api.client.post(NOTIFICATIONS, json=payload, headers=bearer(token))
    return response.status_code


async def test_worker_notification_is_listed_unread(api: Api) -> None:
    reader = await user_token(api)

    status = await post_notification(api, await worker_token(api))
    response = await api.client.get(f"{NOTIFICATIONS}?unread=true", headers=bearer(reader))

    assert status == 202
    items = [i for i in response.json()["items"] if i["event"] == "morning_plan"]
    assert len(items) == 1
    item = items[0]
    assert (item["title"], item["body"], item["severity"]) == ("Kế hoạch sáng", "2 task", "info")
    assert item["approval_id"] is None
    assert item["read_at"] is None


async def test_service_cannot_attach_approval_buttons_to_its_message(api: Api) -> None:
    # Buttons come only with core's own approval_requested; otherwise any notify:send client could
    # put "Duyệt" for another workflow's approval under text it wrote.
    status = await post_notification(api, await worker_token(api), approval_id=str(uuid.uuid4()))

    assert status == 422


async def test_unread_count_header_counts_only_unread(api: Api) -> None:
    reader = await user_token(api)
    worker = await worker_token(api)
    for _ in range(3):
        await post_notification(api, worker)
    first = (await api.client.get(NOTIFICATIONS, headers=bearer(reader))).json()["items"][0]
    await api.client.post(f"{NOTIFICATIONS}/{first['id']}/read", headers=bearer(reader))

    response = await api.client.get(NOTIFICATIONS, headers=bearer(reader))

    unread = [i for i in response.json()["items"] if i["read_at"] is None]
    assert int(response.headers["X-Unread-Count"]) == len(unread)
    assert len(response.json()["items"]) == len(unread) + 1


async def test_mark_read_twice_is_still_204(api: Api) -> None:
    reader = await user_token(api)
    await post_notification(api, await worker_token(api))
    item = (await api.client.get(NOTIFICATIONS, headers=bearer(reader))).json()["items"][0]

    first = await api.client.post(f"{NOTIFICATIONS}/{item['id']}/read", headers=bearer(reader))
    second = await api.client.post(f"{NOTIFICATIONS}/{item['id']}/read", headers=bearer(reader))

    assert (first.status_code, second.status_code) == (204, 204)


async def test_mark_read_unknown_is_404(api: Api) -> None:
    reader = await user_token(api)

    response = await api.client.post(f"{NOTIFICATIONS}/{uuid.uuid4()}/read", headers=bearer(reader))

    assert response.status_code == 404
    assert response.json()["type"] == "urn:hub:problem:notification-not-found"


async def test_user_token_cannot_post_notifications(api: Api) -> None:
    token = await user_token(api)

    assert await post_notification(api, token) == 403


async def test_service_cannot_post_core_security_events(api: Api) -> None:
    assert await post_notification(api, await worker_token(api), event="login_from_new_ip") == 422


async def test_pages_are_newest_first_and_cursor_continues(api: Api) -> None:
    reader = await user_token(api)
    worker = await worker_token(api)
    for index in range(3):
        await post_notification(api, worker, body=f"n{index}")

    first = (await api.client.get(f"{NOTIFICATIONS}?limit=2", headers=bearer(reader))).json()
    cursor = first["next_cursor"]
    second = (
        await api.client.get(f"{NOTIFICATIONS}?limit=2&cursor={cursor}", headers=bearer(reader))
    ).json()

    bodies = [i["body"] for i in first["items"] + second["items"] if i["event"] == "morning_plan"]
    assert bodies == ["n2", "n1", "n0"]


async def test_bad_cursor_is_400(api: Api) -> None:
    reader = await user_token(api)

    response = await api.client.get(f"{NOTIFICATIONS}?cursor=nope", headers=bearer(reader))

    assert response.status_code == 400


@pytest.fixture
async def api_with_dead_bot(
    engine: AsyncEngine, migrated_database: DatabaseSettings, tmp_path: Path
) -> AsyncIterator[Api]:
    async with build_api(
        engine,
        migrated_database,
        tmp_path,
        telegram_url=DEAD_BOT_URL,
        notify_timeout_seconds=NOTIFY_TIMEOUT_SECONDS,
    ) as built:
        yield built


async def test_login_succeeds_when_telegram_is_down(api_with_dead_bot: Api) -> None:
    api = api_with_dead_bot
    started = time.monotonic()

    token = await user_token(api)

    assert time.monotonic() - started < NOTIFY_TIMEOUT_SECONDS
    listed = (await api.client.get(NOTIFICATIONS, headers=bearer(token))).json()["items"]
    assert [i["event"] for i in listed] == ["login_from_new_ip"]


async def test_worker_post_succeeds_when_telegram_is_down(api_with_dead_bot: Api) -> None:
    assert await post_notification(api_with_dead_bot, await worker_token(api_with_dead_bot)) == 202


def cookie_of(set_cookie: str) -> str:
    match = re.match(r"hub_refresh=([^;]*)", set_cookie)
    assert match
    return match.group(1)


async def test_reused_refresh_token_creates_critical_notification(api: Api) -> None:
    reader = await user_token(api)
    login = await api.client.post(
        "/v1/auth/login", json={"username": "khanh", "password": PASSWORD}
    )
    first = cookie_of(login.headers["set-cookie"])
    await api.client.post("/v1/auth/refresh", headers={"Cookie": f"hub_refresh={first}"})
    async with api.engine.begin() as conn:
        await conn.execute(
            update(refresh_tokens)
            .where(refresh_tokens.c.token_hash == hash_refresh_token(first))
            .values(used_at=datetime.now(UTC) - REUSE_GRACE - timedelta(seconds=1))
        )

    await api.client.post("/v1/auth/refresh", headers={"Cookie": f"hub_refresh={first}"})

    items = (await api.client.get(NOTIFICATIONS, headers=bearer(reader))).json()["items"]
    reused = [i for i in items if i["event"] == "refresh_token_reused"]
    assert [(i["severity"], i["title"]) for i in reused] == [
        ("critical", "Phiên đăng nhập bị dùng lại")
    ]
