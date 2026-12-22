"""`/v1/notifications`: services post, the Hub lists and marks read. Thin."""

import uuid
from dataclasses import dataclass
from datetime import datetime
from typing import Annotated

from fastapi import APIRouter, Depends, Response, status
from pydantic import BaseModel, ConfigDict, Field

from core.adapters.http.paging import DEFAULT_LIMIT, LimitQuery, decode_cursor, encode_cursor
from core.application.notifications import (
    MarkNotificationRead,
    PostedNotification,
    PostNotification,
)
from core.application.ports import NotificationRepository
from core.domain.notifications import Notification, Severity
from hub_common.auth import require_scope

READ = Depends(require_scope("hub:read"))
SEND = Depends(require_scope("notify:send"))
UNREAD_HEADER = "X-Unread-Count"
MAX_TITLE = 200
MAX_BODY = 4000
EVENT_PATTERN = r"^[a-z0-9][a-z0-9_.-]{0,63}$"


class NotificationIn(BaseModel):
    # WATCH: không có `approval_id`: nút Duyệt chỉ đi kèm `approval_requested` của chính core.
    # `forbid` để client gửi nó nhận 422 rõ ràng thay vì bị lặng lẽ bỏ qua.
    model_config = ConfigDict(extra="forbid")

    event: Annotated[str, Field(pattern=EVENT_PATTERN)]
    severity: Severity = "info"
    title: Annotated[str, Field(min_length=1, max_length=MAX_TITLE)]
    body: Annotated[str, Field(max_length=MAX_BODY)] = ""


class NotificationOut(BaseModel):
    id: uuid.UUID
    event: str
    severity: Severity
    title: str
    body: str
    details: dict[str, object]
    approval_id: uuid.UUID | None
    created_at: datetime
    read_at: datetime | None


class NotificationPage(BaseModel):
    items: list[NotificationOut]
    next_cursor: str | None


@dataclass(frozen=True, slots=True, kw_only=True)
class NotificationsDeps:
    notifications: NotificationRepository
    post: PostNotification
    mark_read: MarkNotificationRead


def build_notifications_router(deps: NotificationsDeps) -> APIRouter:
    router = APIRouter(prefix="/v1/notifications", tags=["notifications"])

    @router.post("", status_code=status.HTTP_202_ACCEPTED, dependencies=[SEND])
    async def post_notification(body: NotificationIn) -> Response:
        await deps.post(PostedNotification(**body.model_dump()))
        return Response(status_code=status.HTTP_202_ACCEPTED)

    @router.get("", dependencies=[READ])
    async def list_notifications(
        response: Response,
        unread: bool = False,  # noqa: FBT001, FBT002 - a query parameter
        limit: LimitQuery = DEFAULT_LIMIT,
        cursor: str | None = None,
    ) -> NotificationPage:
        after = decode_cursor(cursor) if cursor else None
        items = await deps.notifications.list_recent(unread_only=unread, limit=limit, after=after)
        response.headers[UNREAD_HEADER] = str(await deps.notifications.unread_count())
        last = items[-1] if len(items) == limit else None
        return NotificationPage(
            items=[_out(item) for item in items],
            next_cursor=encode_cursor(last.created_at, last.id) if last else None,
        )

    @router.post(
        "/{notification_id}/read", status_code=status.HTTP_204_NO_CONTENT, dependencies=[READ]
    )
    async def mark_read(notification_id: uuid.UUID) -> Response:
        await deps.mark_read(notification_id)
        return Response(status_code=status.HTTP_204_NO_CONTENT)

    return router


def _out(item: Notification) -> NotificationOut:
    return NotificationOut(
        id=item.id,
        event=item.event,
        severity=item.severity,
        title=item.message.title,
        body=item.message.body,
        details=dict(item.details),
        approval_id=item.message.approval_id,
        created_at=item.created_at,
        read_at=item.read_at,
    )
