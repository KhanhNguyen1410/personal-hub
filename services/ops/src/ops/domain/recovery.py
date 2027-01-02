"""What to do about an approved restart, decided right before it is sent."""

from enum import StrEnum
from typing import Final

MAX_BUSY_ANSWERS: Final = 5


class NextStep(StrEnum):
    RESTART = "restart"
    RECOVERED = "recovered"
    GIVE_UP = "give_up"


def next_step(*, still_down: bool, busy_answers: int) -> NextStep:
    """Decide what an approved restart does now."""
    if still_down:
        if busy_answers < MAX_BUSY_ANSWERS:
            return NextStep.RESTART
        return NextStep.GIVE_UP
    return NextStep.RECOVERED
