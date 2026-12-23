"""`/kill` through aiogram's dispatcher, and through the real app's polling."""

import asyncio
import json
from collections.abc import AsyncIterator
from typing import Any

import pytest
from aiogram import Bot, Dispatcher
from aiogram.client.session.aiohttp import AiohttpSession
from aiogram.client.telegram import TelegramAPIServer
from aiogram.types import Update
from bot_fakes import FakeTradingApi
from fake_bot_api import BOT_TOKEN, OWNER_CHAT, FakeBotApi

from telegram_bot.adapters.telegram.bot import build_kill_router
from telegram_bot.application.kill import ConfirmKill, RequestKill
from telegram_bot.domain.kill import KillNonces

pytestmark = pytest.mark.integration

PROMPT_BUTTON = "Xác nhận kill switch"


@pytest.fixture
async def bot(fake_bot_api: FakeBotApi) -> AsyncIterator[Bot]:
    session = AiohttpSession(api=TelegramAPIServer.from_base(fake_bot_api.base_url))
    bot = Bot(BOT_TOKEN, session=session)
    yield bot
    await session.close()


def command(chat_id: int) -> dict[str, Any]:
    return {
        "update_id": 1,
        "message": {
            "message_id": 3,
            "date": 1_766_000_000,
            "chat": {"id": chat_id, "type": "private"},
            "from": {"id": chat_id, "is_bot": False, "first_name": "K"},
            "text": "/kill",
            "entities": [{"type": "bot_command", "offset": 0, "length": 5}],
        },
    }


def press(chat_id: int, data: str, text: str) -> Update:
    return Update.model_validate(
        {
            "update_id": 2,
            "callback_query": {
                "id": "cb-1",
                "from": {"id": chat_id, "is_bot": False, "first_name": "K"},
                "chat_instance": "x",
                "data": data,
                "message": {
                    "message_id": 7,
                    "date": 1_766_000_000,
                    "chat": {"id": chat_id, "type": "private"},
                    "text": text,
                },
            },
        }
    )


def dispatcher(api: FakeTradingApi) -> Dispatcher:
    nonces = KillNonces(lambda: 0.0)
    dp = Dispatcher()
    dp.include_router(
        build_kill_router(
            RequestKill(nonces=nonces, owner_chat_id=OWNER_CHAT),
            ConfirmKill(api=api, nonces=nonces, owner_chat_id=OWNER_CHAT),
        )
    )
    return dp


def button_data(sent: dict[str, Any]) -> str:
    (button,) = json.loads(sent["reply_markup"])["inline_keyboard"][0]
    assert button["text"] == PROMPT_BUTTON
    data: str = button["callback_data"]
    return data


async def test_kill_command_from_owner_asks_for_confirmation(
    bot: Bot, fake_bot_api: FakeBotApi
) -> None:
    api = FakeTradingApi()

    await dispatcher(api).feed_update(bot, Update.model_validate(command(OWNER_CHAT)))

    assert button_data(fake_bot_api.sent("sendMessage")[0]).startswith("kill:")
    assert api.calls == 0


async def test_pressing_the_button_kills_and_replaces_it(
    bot: Bot, fake_bot_api: FakeBotApi
) -> None:
    api = FakeTradingApi()
    dp = dispatcher(api)
    await dp.feed_update(bot, Update.model_validate(command(OWNER_CHAT)))
    data = button_data(fake_bot_api.sent("sendMessage")[0])

    await dp.feed_update(bot, press(OWNER_CHAT, data, "Dừng?"))

    assert api.calls == 1
    answer = fake_bot_api.sent("answerCallbackQuery")[0]
    assert answer["text"].startswith("Đã bật kill switch")
    assert fake_bot_api.sent("editMessageText")[0]["text"].startswith("Dừng?\n\n→ Đã bật")


async def test_outcome_reaches_the_message_even_if_the_answer_fails(
    bot: Bot, fake_bot_api: FakeBotApi
) -> None:
    api = FakeTradingApi()
    dp = dispatcher(api)
    await dp.feed_update(bot, Update.model_validate(command(OWNER_CHAT)))
    data = button_data(fake_bot_api.sent("sendMessage")[0])
    fake_bot_api.fail.add("answerCallbackQuery")

    await dp.feed_update(bot, press(OWNER_CHAT, data, "Dừng?"))

    assert "Đã bật kill switch" in fake_bot_api.sent("editMessageText")[0]["text"]


async def test_kill_from_foreign_chat_is_ignored(bot: Bot, fake_bot_api: FakeBotApi) -> None:
    api = FakeTradingApi()
    dp = dispatcher(api)

    await dp.feed_update(bot, Update.model_validate(command(999)))
    await dp.feed_update(bot, press(999, "kill:" + "0" * 32, "Dừng?"))

    assert fake_bot_api.calls == []
    assert api.calls == 0


@pytest.mark.usefixtures("api")  # the real app, its lifespan and so its polling
async def test_running_app_answers_kill(fake_bot_api: FakeBotApi) -> None:
    """The wiring in `bootstrap`: the update arrives by long polling."""
    fake_bot_api.updates.append(command(OWNER_CHAT))

    async with asyncio.timeout(10):
        await fake_bot_api.message_sent.wait()

    assert button_data(fake_bot_api.sent("sendMessage")[0]).startswith("kill:")
