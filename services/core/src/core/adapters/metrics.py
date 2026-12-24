"""Counters of `core`: auth outcomes (spec §3.4) and alerts that could not be delivered."""

from collections.abc import Mapping
from typing import Final

from prometheus_client import Counter

from core.application.ports import AuditLog

COUNTED_ACTIONS: Final = (
    "login_succeeded",
    "login_failed",
    "login_mfa_failed",
    "login_blocked",
    "refresh_reused",
    "reauthentication_failed",
    "mfa_setup_rejected",
)

AUTH_EVENTS: Final = Counter(
    "hub_auth_events_total", "Logins and refresh-token reuse, by outcome.", ["event"]
)
NOTIFY_FAILURES: Final = Counter(
    "hub_notify_failures_total", "Notifications a channel could not deliver.", ["channel"]
)
APPROVAL_SIGNAL_FAILURES: Final = Counter(
    "hub_approval_signal_failures_total", "Decisions that could not wake their workflow."
)
for _action in COUNTED_ACTIONS:
    AUTH_EVENTS.labels(event=_action)


class MeteredAuditLog:
    """An `AuditLog` that also counts the actions worth a graph.

    # JAVA≈: decorator pattern: use case chỉ biết `AuditLog`, không biết có metric.
    """

    def __init__(self, audit: AuditLog) -> None:
        self._audit = audit

    async def record(
        self,
        action: str,
        *,
        actor: str | None,
        ip: str | None,
        details: Mapping[str, object] | None = None,
    ) -> None:
        # Before the write: a login refused while the database fails is still a refused login.
        if action in COUNTED_ACTIONS:
            AUTH_EVENTS.labels(event=action).inc()
        await self._audit.record(action, actor=actor, ip=ip, details=details)

    async def recent_successful_ips(self, actor: str, *, limit: int) -> list[str]:
        return await self._audit.recent_successful_ips(actor, limit=limit)
