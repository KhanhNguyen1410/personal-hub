"""Retry policies every activity call must pick from (spec §5.1).

A workflow never calls `execute_activity` without `retry_policy=`; a test in hub_tools reads the
source and fails when one does.
"""

from datetime import timedelta
from typing import Final

from temporalio.common import RetryPolicy

_FIRST_RETRY: Final = timedelta(seconds=1)
_DOUBLING: Final = 2.0
_HTTP_MAX_INTERVAL: Final = timedelta(seconds=30)
_HTTP_ATTEMPTS: Final = 5
_DB_MAX_INTERVAL: Final = timedelta(seconds=10)
_DB_ATTEMPTS: Final = 3


class PermanentActivityError(Exception):
    """A failure that retrying cannot fix, such as a 4xx answer. HTTP_CALL does not retry it."""


# WATCH: RetryPolicy không đặt maximum_attempts nghĩa là thử lại VÔ HẠN; luôn đặt rõ.
NO_RETRY: Final = RetryPolicy(maximum_attempts=1)

# LEARN: Temporal so tên lớp exception mà activity ném ra, nên đổi tên lớp là đổi hành vi retry.
HTTP_CALL: Final = RetryPolicy(
    initial_interval=_FIRST_RETRY,
    backoff_coefficient=_DOUBLING,
    maximum_interval=_HTTP_MAX_INTERVAL,
    maximum_attempts=_HTTP_ATTEMPTS,
    non_retryable_error_types=[PermanentActivityError.__name__],
)

DB_WRITE: Final = RetryPolicy(
    initial_interval=_FIRST_RETRY,
    backoff_coefficient=_DOUBLING,
    maximum_interval=_DB_MAX_INTERVAL,
    maximum_attempts=_DB_ATTEMPTS,
)
