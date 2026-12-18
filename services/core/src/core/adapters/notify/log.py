"""`Notifier` that writes to the log. Telegram replaces it in P3."""

from collections.abc import Mapping
from typing import Literal

import structlog

log = structlog.get_logger()

LEVELS = {"info": "info", "warning": "warning", "critical": "error"}


class LogNotifier:
    async def notify(
        self,
        event: str,
        *,
        severity: Literal["info", "warning", "critical"],
        details: Mapping[str, object],
    ) -> None:
        emit = getattr(log, LEVELS[severity])
        emit("notification", notification=event, severity=severity, **details)
