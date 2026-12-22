"""A button press travels through aiogram's dispatcher to the use case and back to Telegram."""

import uuid
from collections.abc import AsyncIterator

import pytest
from aiogram import Bot, Dispatcher
from aiogram.client.session.aiohttp import AiohttpSession
from aiogram.client.telegram import TelegramAPIServer
from aiogram.types import Update
from bot_fakes import FakeApprovalApi
from fake_bot_api import BOT_TOKEN, OWNER_CHAT, FakeBotApi

from telegram_bot.adapters.telegram.bot import build_router
from telegram_bot.application.decide import HandleDecisionCallback
from telegram_bot.application.ports import DecisionResult
from telegram_bot.domain.callbacks import Verdict, encode_callback

pytestmark = pytest.mark.integration

APPROVAL = uuid.UUID(int=42)


@pytest.fixture
async def bot(fake_bot_api: FakeBotApi) -> AsyncIterator[Bot]:
    session = AiohttpSession(api=TelegramAPIServer.from_base(fake_bot_api.base_url))
    bot = Bot(BOT_TOKEN, session=session)
    yield bot
    await session.close()


def press(chat_id: int, data: str) -> Update:
    return Update.model_validate(
        {
            "update_id": 1,
            "callback_query": {
                "id": "cb-1",
                "from": {"id": chat_id, "is_bot": False, "first_name": "K"},
                "chat_instance": "x",
                "data": data,
                "message": {
                    "message_id": 7,
                    # WATCH: date 0 là cách Telegram đánh dấu tin không còn truy cập được.
                    "date": 1_766_000_000,
                    "chat": {"id": chat_id, "type": "private"},
                    "text": "Dời 2 task?",
                },
            },
        }
    )


def dispatcher(api: FakeApprovalApi) -> Dispatcher:
    dp = Dispatcher()
    dp.include_router(
        build_router(HandleDecisionCallback(api=api, owner_chat_id=OWNER_CHAT), OWNER_CHAT)
    )
    return dp


async def test_owner_press_decides_and_replaces_the_buttons(
    bot: Bot, fake_bot_api: FakeBotApi
) -> None:
    api = FakeApprovalApi()

    await dispatcher(api).feed_update(
        bot, press(OWNER_CHAT, encode_callback(APPROVAL, Verdict.APPROVE))
    )

    assert api.calls == [(APPROVAL, Verdict.APPROVE)]
    assert fake_bot_api.sent("answerCallbackQuery")[0]["text"] == "Đã duyệt"
    edited = fake_bot_api.sent("editMessageText")[0]
    assert edited["text"] == "Dời 2 task?\n\n→ Đã duyệt"
    assert "reply_markup" not in edited or 'inline_keyboard": []' in edited["reply_markup"]


async def test_old_button_pressed_again_shows_already_handled(
    bot: Bot, fake_bot_api: FakeBotApi
) -> None:
    api = FakeApprovalApi(DecisionResult.ALREADY_DECIDED)

    await dispatcher(api).feed_update(
        bot, press(OWNER_CHAT, encode_callback(APPROVAL, Verdict.APPROVE))
    )

    assert fake_bot_api.sent("answerCallbackQuery")[0]["text"] == "Đã xử lý trước đó"


async def test_foreign_chat_press_gets_no_answer(bot: Bot, fake_bot_api: FakeBotApi) -> None:
    api = FakeApprovalApi()

    await dispatcher(api).feed_update(bot, press(999, encode_callback(APPROVAL, Verdict.APPROVE)))

    assert api.calls == []
    assert fake_bot_api.calls == []


async def test_busy_core_keeps_the_buttons(bot: Bot, fake_bot_api: FakeBotApi) -> None:
    api = FakeApprovalApi()
    api.down = True

    await dispatcher(api).feed_update(
        bot, press(OWNER_CHAT, encode_callback(APPROVAL, Verdict.APPROVE))
    )

    assert fake_bot_api.sent("answerCallbackQuery")[0]["text"] == "Hệ thống bận, thử lại"
    assert fake_bot_api.sent("editMessageText") == []
