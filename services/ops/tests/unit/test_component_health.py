"""When a component counts as down (ADR-023)."""

from datetime import UTC, datetime, timedelta

import pytest

from ops.domain.health import ComponentStatus, is_polling, next_status

NOW = datetime(2026, 12, 29, 7, 0, tzinfo=UTC)
MINUTE = timedelta(minutes=1)


def check(*problems: str | None) -> ComponentStatus:
    """The status after these checks, one minute apart, the first one at NOW."""
    status: ComponentStatus | None = None
    for minute, problem in enumerate(problems):
        status = next_status(
            status, component="learning-worker", problem=problem, now=NOW + minute * MINUTE
        )
    assert status is not None
    return status


# Part A: is_polling


def test_a_worker_that_polled_52_seconds_ago_is_alive() -> None:
    assert is_polling(NOW - timedelta(seconds=52), NOW) is True


def test_a_poll_older_than_two_minutes_is_a_miss() -> None:
    assert is_polling(NOW - timedelta(seconds=121), NOW) is False


def test_a_poll_of_exactly_two_minutes_still_counts() -> None:
    assert is_polling(NOW - timedelta(seconds=120), NOW) is True


def test_a_worker_that_never_polled_is_not_alive() -> None:
    assert is_polling(None, NOW) is False


# Part B: next_status


def test_the_first_good_check_is_healthy() -> None:
    assert check(None) == ComponentStatus(
        component="learning-worker",
        healthy=True,
        misses=0,
        detail="ok",
        checked_at=NOW,
        changed_at=NOW,
    )


def test_one_miss_is_not_down_yet() -> None:
    status = check(None, "no poller")

    assert (status.healthy, status.misses, status.detail) == (True, 1, "no poller")


def test_a_first_check_that_fails_is_not_down_yet() -> None:
    status = check("no poller")

    assert (status.healthy, status.misses) == (True, 1)


@pytest.mark.parametrize("misses", [2, 3])
def test_two_misses_in_a_row_are_down(misses: int) -> None:
    status = check(None, *["no poller"] * misses)

    assert (status.healthy, status.misses) == (False, misses)


def test_one_good_check_clears_the_misses() -> None:
    status = check("no poller", "no poller", None)

    assert (status.healthy, status.misses, status.detail) == (True, 0, "ok")


def test_misses_that_are_not_in_a_row_are_not_down() -> None:
    assert check("no poller", None, "no poller").healthy is True


def test_changed_at_moves_only_when_the_state_changes() -> None:
    # good, miss 1, miss 2 (down), miss 3, good again
    history = [None, "no poller", "no poller", "no poller", None]
    changed = [check(*history[: n + 1]).changed_at for n in range(len(history))]

    assert changed == [NOW, NOW, NOW + 2 * MINUTE, NOW + 2 * MINUTE, NOW + 4 * MINUTE]


def test_checked_at_moves_with_every_check() -> None:
    assert check(None, None, None).checked_at == NOW + 2 * MINUTE
