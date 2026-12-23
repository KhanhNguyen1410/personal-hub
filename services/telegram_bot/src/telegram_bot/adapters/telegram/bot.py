"""aiogram side: the buttons, `/start` and `/kill`, and long polling run beside the web app."""

import asyncio
import contextlib
from collections.abc import Awaitable, Callable
from typing import Any
from uuid import uuid4

import structlog
from aiogram import Bot, Dispatcher, F, Router
from aiogram.exceptions import AiogramError
from aiogram.filters import Command
from aiogram.types import (
    CallbackQuery,
    InlineKeyboardButton,
    InlineKeyboardMarkup,
    Message,
    TelegramObject,
)

from hub_common.correlation import request_context
from hub_common.web.health import ReadinessError
from telegram_bot.application.decide import BUSY, HandleDecisionCallback
from telegram_bot.application.kill import PROMPT, ConfirmKill, RequestKill
from telegram_bot.domain.callbacks import PREFIX
from telegram_bot.domain.kill import KILL_PREFIX

log = structlog.get_logger()

ALIVE = "Đang hoạt động"
KILL_LABEL = "Xác nhận kill switch"


async def _with_request_id(
    handler: Callable[[TelegramObject, dict[str, Any]], Awaitable[Any]],
    event: TelegramObject,
    data: dict[str, Any],
) -> Any:
    """No HTTP request brought this update, so it starts an id of its own (`/kill` passes it on)."""
    with request_context(str(uuid4())):
        return await handler(event, data)


def new_dispatcher() -> Dispatcher:
    """A dispatcher that gives every update its own request id."""
    dispatcher = Dispatcher()
    # LEARN: outer middleware chạy trước cả filter, nên log "chat lạ" cũng có id.
    dispatcher.update.outer_middleware(_with_request_id)
    return dispatcher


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


def build_kill_router(request: RequestKill, confirm: ConfirmKill) -> Router:
    """`/kill` sends a confirmation button; only the press stops trading."""
    router = Router()

    @router.message(Command("kill"))
    async def on_kill(message: Message) -> None:
        data = request(chat_id=message.chat.id)
        if data is None:
            return
        button = InlineKeyboardButton(text=KILL_LABEL, callback_data=data)
        await message.answer(PROMPT, reply_markup=InlineKeyboardMarkup(inline_keyboard=[[button]]))

    @router.callback_query(F.data.startswith(KILL_PREFIX))
    async def on_confirm(query: CallbackQuery) -> None:
        chat_id = query.message.chat.id if query.message else query.from_user.id
        reply = await confirm(chat_id=chat_id, data=query.data or "")
        if reply is None:
            return
        # WATCH: trading có thể trả lời chậm tới mức Telegram từ chối `answer`; kết quả của kill
        # switch vẫn phải đến được tin nhắn.
        try:
            await query.answer(reply.text, show_alert=True)
        except AiogramError as err:
            log.warning("telegram_answer_failed", error=str(err))
        if reply.final and isinstance(query.message, Message):
            await _close(query.message, reply.text)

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
