"""aiogram side: the button and `/start` handlers, and long polling run beside the web app."""

import asyncio
import contextlib

import structlog
from aiogram import Bot, Dispatcher, F, Router
from aiogram.exceptions import AiogramError
from aiogram.filters import Command
from aiogram.types import CallbackQuery, Message

from hub_common.web.health import ReadinessError
from telegram_bot.application.decide import BUSY, HandleDecisionCallback
from telegram_bot.domain.callbacks import PREFIX

log = structlog.get_logger()

ALIVE = "Đang hoạt động"


def build_router(handle: HandleDecisionCallback, owner_chat_id: int) -> Router:
    """Thin handlers: call the use case, answer, edit the original message."""
    router = Router()

    @router.callback_query(F.data.startswith(PREFIX))
    async def on_button(query: CallbackQuery) -> None:
        chat_id = query.message.chat.id if query.message else query.from_user.id
        text = await handle(chat_id=chat_id, data=query.data or "")
        if not text:
            return  # a foreign chat: say nothing at all
        await query.answer(text)
        if text != BUSY and isinstance(query.message, Message):
            await _close(query.message, text)

    @router.message(Command("start"))
    async def on_start(message: Message) -> None:
        if message.chat.id != owner_chat_id:
            log.warning("telegram_foreign_chat", chat_id=message.chat.id)
            return
        await message.answer(ALIVE)

    return router


async def _close(message: Message, outcome: str) -> None:
    """Drop the buttons and add the outcome, so an old message cannot be pressed by mistake."""
    try:
        await message.edit_text(f"{message.text or ''}\n\n→ {outcome}", reply_markup=None)
    except AiogramError as err:
        # Too old to edit, or unchanged: the answer already told the user.
        log.info("telegram_edit_failed", error=str(err))


class Polling:
    """Runs `Dispatcher.start_polling` as a task of the web app's lifespan.

    # LEARN: không dùng TaskGroup: polling chết thì TaskGroup huỷ luôn web app, còn ta muốn web
    # vẫn sống và `/health/ready` báo 503 để Docker/ops thấy.
    """

    def __init__(self, dispatcher: Dispatcher, bot: Bot, *, timeout_seconds: int) -> None:
        self._dispatcher = dispatcher
        self._bot = bot
        self._timeout = timeout_seconds
        self._task: asyncio.Task[None] | None = None

    def start(self) -> None:
        self._task = asyncio.create_task(
            self._dispatcher.start_polling(
                self._bot,
                polling_timeout=self._timeout,
                handle_signals=False,  # uvicorn owns SIGTERM
                close_bot_session=False,  # the app closes it, after the web side
            )
        )
        self._task.add_done_callback(_log_stop)

    async def check(self) -> None:
        """Readiness check: raises `ReadinessError` once polling has ended."""
        if self._task is None or self._task.done():
            message = "polling is not running"
            raise ReadinessError(message)

    async def stop(self) -> None:
        if self._task is None:
            return
        if not self._task.done():
            await self._dispatcher.stop_polling()
        # Its failure was logged by `_log_stop`; shutting down must not raise it again.
        with contextlib.suppress(Exception):
            await self._task


def _log_stop(task: asyncio.Task[None]) -> None:
    error = None if task.cancelled() else task.exception()
    if error is not None:
        log.error("telegram_polling_stopped", error=f"{type(error).__name__}: {error}")
