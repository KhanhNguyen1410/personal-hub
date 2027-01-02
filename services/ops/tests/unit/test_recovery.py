"""What to do about an approved restart, decided right before it is sent."""

import pytest

from ops.domain.recovery import MAX_BUSY_ANSWERS, NextStep, next_step


def test_a_dead_service_is_restarted() -> None:
    assert next_step(still_down=True, busy_answers=0) is NextStep.RESTART


def test_a_service_that_is_back_needs_no_restart() -> None:
    assert next_step(still_down=False, busy_answers=0) is NextStep.RECOVERED


@pytest.mark.parametrize("busy_answers", [1, 4])
def test_a_busy_server_is_asked_again(busy_answers: int) -> None:
    assert next_step(still_down=True, busy_answers=busy_answers) is NextStep.RESTART


@pytest.mark.parametrize("busy_answers", [5, 6])
def test_a_server_that_stays_busy_is_given_up(busy_answers: int) -> None:
    assert next_step(still_down=True, busy_answers=busy_answers) is NextStep.GIVE_UP


def test_back_beats_busy() -> None:
    assert next_step(still_down=False, busy_answers=5) is NextStep.RECOVERED


def test_the_server_may_be_busy_five_times() -> None:
    assert MAX_BUSY_ANSWERS == 5
