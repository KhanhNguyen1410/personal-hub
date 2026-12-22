"""A `KillSwitchStarter` for API tests: records the halt ids, or fails like a dead Temporal."""

import uuid
from dataclasses import dataclass, field

from trading.domain.errors import KillSwitchNotStarted


@dataclass(slots=True)
class FakeKillSwitchStarter:
    fail: bool = False
    started: list[uuid.UUID] = field(default_factory=list)
    running: bool = False

    async def start(self, halt_id: uuid.UUID) -> str:
        if self.fail:
            message = "temporal is down"
            raise KillSwitchNotStarted(message)
        if halt_id not in self.started:  # same workflow id twice counts as already running
            self.started.append(halt_id)
        return f"trading.kill-switch.{halt_id}"

    async def is_running(self, halt_id: uuid.UUID) -> bool:  # noqa: ARG002 - one halt at a time
        if self.fail:
            message = "temporal is down"
            raise KillSwitchNotStarted(message)
        return self.running
