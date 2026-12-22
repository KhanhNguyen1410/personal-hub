"""Send one notification to several channels; a failing channel never fails the caller."""

from collections import Counter
from collections.abc import Mapping, Sequence

import structlog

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
        # Failures per channel since start; there is no metrics endpoint yet (P5), the log has
        # each one too.
        self.failures: Counter[str] = Counter()

    async def notify(
        self, event: str, *, severity: Severity, details: Mapping[str, object]
    ) -> None:
        for notifier in self._notifiers:
            try:
                await notifier.notify(event, severity=severity, details=details)
            except NotifyFailed as err:
                channel = type(notifier).__name__
                self.failures[channel] += 1
                log.warning(
                    "notify_failed",
                    channel=channel,
                    notification=event,
                    error=str(err),
                    failures=self.failures[channel],
                )
