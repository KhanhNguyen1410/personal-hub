"""When a component counts as down (ADR-023)."""

from dataclasses import dataclass
from datetime import datetime, timedelta
from typing import Final

STALE_AFTER: Final = timedelta(seconds=120)
MISSES_BEFORE_DOWN: Final = 2


def is_polling(last_poll: datetime | None, now: datetime) -> bool:
    """Return True if the component is polling (i.e. not stale)."""
    if last_poll is None:
        return False
    return now - last_poll <= STALE_AFTER


@dataclass(frozen=True, slots=True, kw_only=True)
class ComponentStatus:
    component: str
    healthy: bool
    misses: int
    detail: str
    checked_at: datetime
    changed_at: datetime


def next_status(
    previous: ComponentStatus | None, *, component: str, problem: str | None, now: datetime
) -> ComponentStatus:
    """Return the next status for a component, given the previous status and current time."""

    if problem is None:
        misses = 0
    elif previous is None:
        misses = 1
    else:
        misses = previous.misses + 1

    healthy = misses < MISSES_BEFORE_DOWN
    detail = "ok" if problem is None else problem

    changed_at = now if previous is None or previous.healthy != healthy else previous.changed_at

    return ComponentStatus(
        component=component,
        healthy=healthy,
        misses=misses,
        detail=detail,
        checked_at=now,
        changed_at=changed_at,
    )
