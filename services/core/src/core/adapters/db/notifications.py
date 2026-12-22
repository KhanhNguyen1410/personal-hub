"""`NotificationRepository` on Postgres."""

import uuid
from datetime import datetime
from typing import cast

from sqlalchemy import RowMapping, func, insert, select, tuple_, update
from sqlalchemy.ext.asyncio import AsyncEngine

from core.adapters.db.tables import notifications
from core.domain.notifications import Message, Notification, Severity


def to_notification(row: RowMapping) -> Notification:
    return Notification(
        id=row["id"],
        event=row["event"],
        severity=cast(Severity, row["severity"]),
        message=Message(title=row["title"], body=row["body"], approval_id=row["approval_id"]),
        details=row["details"],
        created_at=row["created_at"],
        read_at=row["read_at"],
    )


class SqlNotificationRepository:
    def __init__(self, engine: AsyncEngine) -> None:
        self._engine = engine

    async def add(self, notification: Notification) -> None:
        message = notification.message
        async with self._engine.begin() as conn:
            await conn.execute(
                insert(notifications).values(
                    id=notification.id,
                    event=notification.event,
                    severity=notification.severity,
                    title=message.title,
                    body=message.body,
                    details=dict(notification.details),
                    approval_id=message.approval_id,
                    created_at=notification.created_at,
                )
            )

    async def list_recent(
        self, *, unread_only: bool, limit: int, after: tuple[datetime, uuid.UUID] | None
    ) -> list[Notification]:
        statement = select(notifications)
        if unread_only:
            statement = statement.where(notifications.c.read_at.is_(None))
        if after is not None:
            # LEARN: keyset pagination: lấy dòng "nhỏ hơn" cặp (created_at, id) cuối trang trước,
            # không dùng OFFSET (OFFSET càng sâu càng chậm và lệch khi có dòng mới).
            key = tuple_(notifications.c.created_at, notifications.c.id)
            statement = statement.where(key < tuple_(*after))
        statement = statement.order_by(
            notifications.c.created_at.desc(), notifications.c.id.desc()
        ).limit(limit)
        async with self._engine.connect() as conn:
            rows = (await conn.execute(statement)).mappings().all()
        return [to_notification(row) for row in rows]

    async def unread_count(self) -> int:
        statement = select(func.count()).where(notifications.c.read_at.is_(None))
        async with self._engine.connect() as conn:
            return int((await conn.execute(statement)).scalar_one())

    async def mark_read(self, notification_id: uuid.UUID, *, now: datetime) -> bool:
        # WATCH: coalesce giữ lần đọc đầu; gọi lại vẫn trả dòng (204), không đổi read_at.
        statement = (
            update(notifications)
            .where(notifications.c.id == notification_id)
            .values(read_at=func.coalesce(notifications.c.read_at, now))
            .returning(notifications.c.id)
        )
        async with self._engine.begin() as conn:
            return (await conn.execute(statement)).first() is not None
