"""An update has no HTTP request around it, so it gets its own id; `/kill` carries it on."""

from uuid import UUID

import structlog
from aiogram import Bot, Router
from aiogram.types import Message, Update

from hub_common.correlation import request_id_var
from telegram_bot.adapters.telegram.bot import new_dispatcher


def message_update(update_id: int) -> Update:
    chat = {"id": 1, "type": "private"}
    message = {"message_id": update_id, "date": 1_766_000_000, "chat": chat, "text": "hi"}
    return Update.model_validate({"update_id": update_id, "message": message})


async def test_every_telegram_update_gets_its_own_request_id() -> None:
    seen: list[tuple[str | None, object]] = []
    router = Router()

    @router.message()
    async def record(_: Message) -> None:
        logged = structlog.contextvars.get_contextvars().get("request_id")
        seen.append((request_id_var.get(), logged))

    dispatcher = new_dispatcher()
    dispatcher.include_router(router)
    bot = Bot("1:test")

    await dispatcher.feed_update(bot, message_update(1))
    await dispatcher.feed_update(bot, message_update(2))

    (first, first_logged), (second, second_logged) = seen
    assert UUID(str(first))
    assert UUID(str(second))
    assert first != second
    assert (first_logged, second_logged) == (first, second)
    assert request_id_var.get() is None
