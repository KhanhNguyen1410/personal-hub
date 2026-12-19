"""The pure backoff rules."""

from datetime import UTC, datetime, timedelta

import pytest

from core.domain.backoff import AttemptState, active_block, block_duration, next_state

NOW = datetime(2026, 12, 18, 9, 0, tzinfo=UTC)


@pytest.mark.parametrize(
    ("failures", "seconds"),
    [(0, 0), (2, 0), (3, 1), (4, 2), (5, 4), (13, 900), (50, 900)],
)
def test_block_duration_doubles_and_caps(failures: int, seconds: int) -> None:
    assert block_duration(failures) == timedelta(seconds=seconds)


def test_first_failure_starts_counting_without_blocking() -> None:
    state = next_state(None, NOW)

    assert state == AttemptState(consecutive_failures=1, last_failure_at=NOW, blocked_until=None)


def test_third_failure_blocks_for_one_second() -> None:
    previous = AttemptState(consecutive_failures=2, last_failure_at=NOW, blocked_until=None)

    state = next_state(previous, NOW + timedelta(seconds=5))

    assert state.consecutive_failures == 3
    assert state.blocked_until == NOW + timedelta(seconds=6)


def test_failures_older_than_24h_are_forgotten() -> None:
    previous = AttemptState(consecutive_failures=9, last_failure_at=NOW, blocked_until=None)

    state = next_state(previous, NOW + timedelta(hours=24, seconds=1))

    assert state.consecutive_failures == 1


def test_active_block_ends_exactly_at_blocked_until() -> None:
    blocked_until = NOW + timedelta(seconds=1)
    state = AttemptState(consecutive_failures=3, last_failure_at=NOW, blocked_until=blocked_until)

    assert active_block(state, NOW) == blocked_until
    assert active_block(state, blocked_until) is None
    assert active_block(None, NOW) is None
