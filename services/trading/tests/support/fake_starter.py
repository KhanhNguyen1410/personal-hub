"""A `KillSwitchStarter` for API tests: records the halt ids, or fails like a dead Temporal."""

import uuid
from dataclasses import dataclass, field


@dataclass(slots=True)
class FakeKillSwitchStarter:
    fail: bool = False
    started: list[uuid.UUID] = field(default_factory=list)

    async def start(self, halt_id: uuid.UUID) -> str:
        if self.fail:
            message = "temporal is down"
            raise ConnectionError(message)
        if halt_id not in self.started:  # same workflow id twice counts as already running
            self.started.append(halt_id)
        return f"trading.kill-switch.{halt_id}"
