"""The shared activity retry policies."""

from datetime import timedelta

from hub_common.temporal.retry import (
    DB_WRITE,
    HTTP_CALL,
    NO_RETRY,
    OUTAGE_BUDGET,
    OUTAGE_TOLERANT,
    PermanentActivityError,
)


def test_no_retry_allows_exactly_one_attempt() -> None:
    assert NO_RETRY.maximum_attempts == 1


def test_http_call_does_not_retry_permanent_errors() -> None:
    # Temporal matches the class name of the exception the activity raised.
    assert HTTP_CALL.non_retryable_error_types == [PermanentActivityError.__name__]


def test_http_call_backs_off_up_to_thirty_seconds_over_five_attempts() -> None:
    assert (HTTP_CALL.maximum_attempts, HTTP_CALL.maximum_interval) == (5, timedelta(seconds=30))


def test_db_write_gives_up_after_three_attempts() -> None:
    assert (DB_WRITE.maximum_attempts, DB_WRITE.maximum_interval) == (3, timedelta(seconds=10))


def test_outage_tolerant_retries_for_the_whole_catchup_window() -> None:
    # Capped at one minute between tries, the attempts outlast the hour-long budget.
    assert OUTAGE_TOLERANT.maximum_interval == timedelta(minutes=1)
    assert OUTAGE_TOLERANT.maximum_attempts * 60 > OUTAGE_BUDGET.total_seconds()
    assert OUTAGE_TOLERANT.non_retryable_error_types == [PermanentActivityError.__name__]
