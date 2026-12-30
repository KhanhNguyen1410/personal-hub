"""Read use cases for the API."""

from dataclasses import dataclass
from datetime import datetime

from ops.application.components import Component
from ops.application.ports import StatusStore
from ops.domain.health import ComponentStatus


@dataclass(frozen=True, slots=True, kw_only=True)
class HealthView:
    checked_at: datetime | None
    components: tuple[ComponentStatus, ...]


@dataclass(frozen=True, slots=True, kw_only=True)
class GetHealth:
    """The stored statuses of what is watched now, in the configured order."""

    statuses: StatusStore
    watched: tuple[Component, ...]

    async def __call__(self) -> HealthView:
        stored = await self.statuses.read()
        components = tuple(stored[name] for name in self.watched if name in stored)
        # The oldest one: a page is only as fresh as its stalest number.
        checked_at = min((status.checked_at for status in components), default=None)
        return HealthView(checked_at=checked_at, components=components)
