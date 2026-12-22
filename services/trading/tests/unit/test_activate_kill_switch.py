"""`ActivateKillSwitch` converts only the starter's declared failure (carried item d).

Before: `except Exception` turned every bug into "not started" (503). Now the starter port's
contract is `KillSwitchNotStarted`; a programming error surfaces as the bug it is. Either way the
halt was written FIRST.
"""

import uuid
from dataclasses import dataclass, field
from datetime import UTC, datetime

import pytest

from trading.application.kill_switch import ActivateKillSwitch
from trading.domain.errors import KillSwitchNotStarted
from trading.domain.journal import HaltState

NOW = datetime(2026, 12, 22, 3, 0, tzinfo=UTC)
HALT_ID = uuid.UUID("0123456789abcdef0123456789abcdef")


@dataclass
class RecordingRiskState:
    events: list[str] = field(default_factory=list)

    async def halt(self, *, by: str, now: datetime) -> HaltState:
        self.events.append(f"halt:{by}")
        return HaltState(
            halted=True, halt_id=HALT_ID, halted_at=now, halted_by=by, released_at=None
        )


@dataclass
class Starter:
    events: list[str]
    error: Exception | None = None

    async def start(self, halt_id: uuid.UUID) -> str:
        self.events.append("start")
        if self.error is not None:
            raise self.error
        return f"trading.kill-switch.{halt_id}"

    async def is_running(self, halt_id: uuid.UUID) -> bool:  # noqa: ARG002
        return False


def activate(
    starter_error: Exception | None = None,
) -> tuple[ActivateKillSwitch, RecordingRiskState]:
    risk_state = RecordingRiskState()
    starter = Starter(risk_state.events, starter_error)
    use_case = ActivateKillSwitch(
        risk_state=risk_state,  # type: ignore[arg-type]
        starter=starter,
        clock=lambda: NOW,
    )
    return use_case, risk_state


async def test_halt_is_written_before_the_workflow_is_started() -> None:
    use_case, risk_state = activate()

    started = await use_case(by="hub")

    assert risk_state.events == ["halt:hub", "start"]
    assert started.workflow_id == f"trading.kill-switch.{HALT_ID}"


async def test_a_starter_that_could_not_reach_the_engine_gives_not_started() -> None:
    use_case, risk_state = activate(KillSwitchNotStarted("temporal is down"))

    with pytest.raises(KillSwitchNotStarted):
        await use_case(by="hub")

    assert risk_state.events == ["halt:hub", "start"]  # halted stays: the halt came first


async def test_a_programming_error_in_the_starter_is_not_disguised_as_not_started() -> None:
    use_case, risk_state = activate(AttributeError("bug"))

    with pytest.raises(AttributeError):
        await use_case(by="hub")

    assert risk_state.events[0] == "halt:hub"
