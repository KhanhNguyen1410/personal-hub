"""`Notifier` that stores the notification for the Hub's bell."""

from collections.abc import Mapping

from sqlalchemy.exc import SQLAlchemyError

from core.application.notifications import new_notification
from core.application.ports import Clock, NotificationRepository
from core.domain.errors import NotifyFailed
from core.domain.notifications import Severity


class DbNotifier:
    def __init__(self, repository: NotificationRepository, clock: Clock) -> None:
        self._repository = repository
        self._clock = clock

    async def notify(
        self, event: str, *, severity: Severity, details: Mapping[str, object]
    ) -> None:
        notification = new_notification(
            event, severity=severity, details=details, now=self._clock()
        )
        try:
            await self._repository.add(notification)
        except (SQLAlchemyError, OSError, TimeoutError) as err:
            message = f"could not store notification: {type(err).__name__}"
            raise NotifyFailed(message) from err
