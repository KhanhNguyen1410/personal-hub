"""Turn an event into a Vietnamese message, store it, and the use cases of `/v1/notifications`."""

import uuid
from collections.abc import Mapping
from dataclasses import dataclass
from datetime import datetime
from typing import Final

from core.application.ports import Clock, NotificationRepository, Notifier
from core.domain.errors import NotificationNotFound, ReservedEvent
from core.domain.notifications import Message, Notification, Severity

# One table for every event `core` raises itself: (title, body template over `details`).
TEMPLATES: Final[Mapping[str, tuple[str, str]]] = {
    "login_from_new_ip": ("Đăng nhập từ IP mới", "Tài khoản {username} vừa đăng nhập từ {ip}."),
    "login_mfa_failed": (
        "Đúng mật khẩu nhưng sai mã 2FA",
        "Tài khoản {username}, từ {ip}. Nếu không phải bạn thì mật khẩu đã lộ, hãy đổi ngay.",
    ),
    "mfa_device_changed": (
        "Đã đổi thiết bị 2FA",
        "Thực hiện từ {ip}. Nếu không phải bạn, hãy chạy reset-mfa trên máy chủ.",
    ),
    "recovery_codes_replaced": (
        "Đã tạo lại mã khôi phục",
        "Thực hiện từ {ip}. Nếu không phải bạn, hãy chạy reset-mfa trên máy chủ.",
    ),
    "refresh_token_reused": (
        "Phiên đăng nhập bị dùng lại",
        "Refresh token của người dùng {user_id} bị dùng lại từ {ip}; phiên đó đã bị huỷ.",
    ),
    "service_token_denied": (
        "Từ chối cấp service token",
        "Client {client_id} bị từ chối ({reason}).",
    ),
    "approval_requested": ("Có yêu cầu cần duyệt", "{title}"),
}
# Keys that become columns, not part of the stored `details`.
MESSAGE_KEYS: Final = frozenset({"title", "body", "approval_id"})
UNKNOWN: Final = "?"


class _Lenient(dict[str, object]):
    """A template with a missing detail shows `?` instead of raising KeyError."""

    def __missing__(self, key: str) -> str:
        return UNKNOWN


def describe(event: str, *, details: Mapping[str, object]) -> Message:
    """The message for `event`: from the table when `core` knows the event, else from details."""
    template = TEMPLATES.get(event)
    if template is None:
        title, body = str(details.get("title", event)), str(details.get("body", ""))
    else:
        title, body = template[0], template[1].format_map(_Lenient(details))
    return Message(title=title, body=body, approval_id=_approval_id(details.get("approval_id")))


def _approval_id(raw: object) -> uuid.UUID | None:
    if isinstance(raw, uuid.UUID):
        return raw
    try:
        return uuid.UUID(str(raw)) if raw is not None else None
    except ValueError:
        # WATCH: id hỏng thì bỏ, không làm hỏng cả thông báo (Notifier là best-effort).
        return None


def new_notification(
    event: str, *, severity: Severity, details: Mapping[str, object], now: datetime
) -> Notification:
    """The notification to store for `event`."""
    return Notification(
        id=uuid.uuid4(),
        event=event,
        severity=severity,
        message=describe(event, details=details),
        details={key: value for key, value in details.items() if key not in MESSAGE_KEYS},
        created_at=now,
    )


@dataclass(frozen=True, slots=True, kw_only=True)
class PostedNotification:
    event: str
    severity: Severity
    title: str
    body: str


@dataclass(frozen=True, slots=True, kw_only=True)
class PostNotification:
    """A service (worker) posts a notification: stored for sure, then relayed best-effort."""

    repository: NotificationRepository
    clock: Clock
    relay: Notifier

    async def __call__(self, posted: PostedNotification) -> None:
        """Raises:
        ReservedEvent: the event name belongs to `core`'s own alerts.
        """
        # WATCH: service có `notify:send` không được giả cảnh báo bảo mật của core.
        if posted.event in TEMPLATES:
            message = f"event {posted.event} is reserved for core"
            raise ReservedEvent(message)
        details: dict[str, object] = {"title": posted.title, "body": posted.body}
        # LEARN: ghi DB trước và để lỗi DB nổi lên (worker sẽ thử lại); kênh khác best-effort.
        await self.repository.add(
            new_notification(
                posted.event, severity=posted.severity, details=details, now=self.clock()
            )
        )
        await self.relay.notify(posted.event, severity=posted.severity, details=details)


@dataclass(frozen=True, slots=True, kw_only=True)
class MarkNotificationRead:
    repository: NotificationRepository
    clock: Clock

    async def __call__(self, notification_id: uuid.UUID) -> None:
        """Mark read; marking twice is fine.

        Raises:
            NotificationNotFound: no notification has this id.
        """
        if not await self.repository.mark_read(notification_id, now=self.clock()):
            raise NotificationNotFound
