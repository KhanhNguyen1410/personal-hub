"""Send one notification to several channels; a failing channel never fails the caller."""

from collections.abc import Mapping, Sequence

import structlog

from core.adapters.metrics import NOTIFY_FAILURES
from core.application.ports import Notifier
from core.domain.errors import NotifyFailed
from core.domain.notifications import Severity

log = structlog.get_logger()


class FanoutNotifier:
    """Calls every notifier in order.

    # LEARN: Notifier là best-effort (G2): bot chết không được làm login lỗi. Mỗi kênh tự đổi lỗi
    # I/O của nó thành NotifyFailed; ở đây chỉ bắt đúng lỗi đó, nên bug thật vẫn lộ ra.
    """

    def __init__(self, notifiers: Sequence[Notifier]) -> None:
        self._notifiers = tuple(notifiers)

    async def notify(
        self, event: str, *, severity: Severity, details: Mapping[str, object]
    ) -> None:
        for notifier in self._notifiers:
            try:
                await notifier.notify(event, severity=severity, details=details)
            except NotifyFailed as err:
                channel = type(notifier).__name__
                NOTIFY_FAILURES.labels(channel=channel).inc()
                log.warning(
                    "notify_failed",
                    channel=channel,
                    notification=event,
                    error=str(err),
                )
