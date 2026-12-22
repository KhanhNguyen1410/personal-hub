"""`POST /v1/messages`: core asks the bot to send a message. Thin."""

import uuid
from typing import Annotated

from fastapi import APIRouter, Depends, Response, status
from pydantic import BaseModel, Field

from hub_common.auth import require_scope
from telegram_bot.application.ports import Messenger

MAX_TEXT = 4096  # Telegram's limit for one message


class MessageIn(BaseModel):
    text: Annotated[str, Field(min_length=1, max_length=MAX_TEXT)]
    approval_id: uuid.UUID | None = None


def build_messages_router(messenger: Messenger) -> APIRouter:
    router = APIRouter(prefix="/v1/messages", tags=["messages"])

    @router.post(
        "",
        status_code=status.HTTP_202_ACCEPTED,
        dependencies=[Depends(require_scope("telegram:send"))],
    )
    async def send_message(body: MessageIn) -> Response:
        await messenger.send(body.text, approval_id=body.approval_id)
        return Response(status_code=status.HTTP_202_ACCEPTED)

    return router
