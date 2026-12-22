"""`POST /v1/messages` and readiness, with a fake Bot API behind aiogram."""

import asyncio
import json
import uuid

import pytest
from fake_bot_api import OWNER_CHAT, FakeBotApi
from httpx import AsyncClient

from hub_common.testing.tokens import TokenFactory

pytestmark = pytest.mark.integration

MESSAGES = "/v1/messages"
SETTLE_SECONDS = 0.3


def bearer(tokens: TokenFactory, *scopes: str) -> dict[str, str]:
    token = tokens.issue(subject="client:core", scopes=scopes)
    return {"Authorization": f"Bearer {token}"}


async def test_messages_endpoint_requires_telegram_send_scope(
    api: AsyncClient, tokens: TokenFactory
) -> None:
    response = await api.post(MESSAGES, json={"text": "hi"}, headers=bearer(tokens, "notify:send"))

    assert response.status_code == 403


async def test_plain_message_goes_to_the_owner_without_buttons(
    api: AsyncClient, tokens: TokenFactory, fake_bot_api: FakeBotApi
) -> None:
    response = await api.post(
        MESSAGES, json={"text": "Xin chào"}, headers=bearer(tokens, "telegram:send")
    )

    assert response.status_code == 202
    sent = fake_bot_api.sent("sendMessage")
    assert [(int(m["chat_id"]), m["text"]) for m in sent] == [(OWNER_CHAT, "Xin chào")]
    assert "reply_markup" not in sent[0]


async def test_message_with_approval_has_two_buttons(
    api: AsyncClient, tokens: TokenFactory, fake_bot_api: FakeBotApi
) -> None:
    approval_id = uuid.uuid4()

    response = await api.post(
        MESSAGES,
        json={"text": "Dời 2 task?", "approval_id": str(approval_id)},
        headers=bearer(tokens, "telegram:send"),
    )

    assert response.status_code == 202
    markup = json.loads(fake_bot_api.sent("sendMessage")[0]["reply_markup"])
    buttons = [button for row in markup["inline_keyboard"] for button in row]
    assert [(b["text"], b["callback_data"]) for b in buttons] == [
        ("Duyệt", f"ap:{approval_id.hex}:a"),
        ("Từ chối", f"ap:{approval_id.hex}:r"),
    ]


async def test_bot_api_failure_is_502(
    api: AsyncClient, tokens: TokenFactory, fake_bot_api: FakeBotApi
) -> None:
    fake_bot_api.fail.add("sendMessage")

    response = await api.post(MESSAGES, json={"text": "x"}, headers=bearer(tokens, "telegram:send"))

    assert response.status_code == 502
    assert response.json()["type"] == "urn:hub:problem:telegram-unavailable"


async def test_ready_while_polling(api: AsyncClient, fake_bot_api: FakeBotApi) -> None:
    await asyncio.sleep(SETTLE_SECONDS)

    response = await api.get("/health/ready")

    assert response.status_code == 200
    assert fake_bot_api.sent("getUpdates")


@pytest.fixture
def revoked_token(fake_bot_api: FakeBotApi) -> None:
    fake_bot_api.unauthorized = True


# Listed before `api`, so getMe already answers 401 when polling starts.
@pytest.mark.usefixtures("revoked_token")
async def test_ready_is_503_when_polling_stopped(api: AsyncClient) -> None:
    await asyncio.sleep(SETTLE_SECONDS)

    response = await api.get("/health/ready")

    assert response.status_code == 503
    assert response.json()["checks"] == {"polling": "fail"}
