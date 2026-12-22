"""`Messenger` on aiogram: send to the owner's chat, with approval buttons when asked."""

import uuid

from aiogram import Bot
from aiogram.exceptions import AiogramError
from aiogram.types import InlineKeyboardButton, InlineKeyboardMarkup

from telegram_bot.domain.callbacks import Verdict, encode_callback
from telegram_bot.domain.errors import TelegramUnavailable

APPROVE_LABEL = "Duyệt"
REJECT_LABEL = "Từ chối"


def approval_keyboard(approval_id: uuid.UUID) -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(
        inline_keyboard=[
            [
                InlineKeyboardButton(
                    text=APPROVE_LABEL, callback_data=encode_callback(approval_id, Verdict.APPROVE)
                ),
                InlineKeyboardButton(
                    text=REJECT_LABEL, callback_data=encode_callback(approval_id, Verdict.REJECT)
                ),
            ]
        ]
    )


class AiogramMessenger:
    def __init__(self, bot: Bot, chat_id: int, *, timeout_seconds: int) -> None:
        self._bot = bot
        self._chat_id = chat_id
        self._timeout = timeout_seconds

    async def send(self, text: str, *, approval_id: uuid.UUID | None) -> None:
        markup = approval_keyboard(approval_id) if approval_id else None
        try:
            await self._bot.send_message(
                self._chat_id, text, reply_markup=markup, request_timeout=self._timeout
            )
        # LEARN: aiogram bọc lỗi mạng và lỗi API (4xx/5xx) đều dưới AiogramError.
        except (AiogramError, TimeoutError) as err:
            message = f"Bot API failed: {type(err).__name__}"
            raise TelegramUnavailable(message) from err
