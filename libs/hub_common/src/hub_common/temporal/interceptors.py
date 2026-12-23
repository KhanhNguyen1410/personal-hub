"""Give every activity the request id of its workflow, and report its failure once."""

from typing import Any, Final, override

import structlog
from temporalio import activity
from temporalio.exceptions import ApplicationError
from temporalio.exceptions import CancelledError as TemporalCancelledError
from temporalio.worker import ActivityInboundInterceptor, ExecuteActivityInput, Interceptor

from hub_common.correlation import request_context, request_id_from_baggage
from hub_common.otel import tag_request_id

LAST_ATTEMPT_EVENT: Final = "activity_failed"  # level error
RETRY_EVENT: Final = "activity_attempt_failed"  # level warning
# A policy that tries more often than this (OUTAGE_TOLERANT: 100 times in an hour) also reports an
# error at this attempt, so that a long outage is not silent until it is over.
PATIENT_ATTEMPTS: Final = 5

log = structlog.get_logger()


class ActivityContextInterceptor(Interceptor):
    """Binds the request id and the activity's coordinates to every log line of the activity.

    Goes to `Worker(interceptors=...)`; `TracingInterceptor`, which carries the baggage, is on the
    client and therefore runs outside this one.
    """

    # JAVA≈: một HandlerInterceptor đặt MDC trước khi vào @ActivityImpl và ghi log khi nó ném lỗi.

    @override
    def intercept_activity(self, next: ActivityInboundInterceptor) -> ActivityInboundInterceptor:
        return _ActivityContext(next)


class _ActivityContext(ActivityInboundInterceptor):
    @override
    async def execute_activity(self, input: ExecuteActivityInput) -> Any:
        info = activity.info()
        # A Schedule has no request behind it: its run id (a UUID) groups the whole run instead.
        request_id = request_id_from_baggage() or info.workflow_run_id or info.activity_id
        tag_request_id(request_id)  # on `RunActivity:...`, opened by TracingInterceptor
        with (
            request_context(request_id),
            structlog.contextvars.bound_contextvars(
                workflow_id=info.workflow_id,
                workflow_run_id=info.workflow_run_id,
                activity=info.activity_type,
                attempt=info.attempt,
            ),
        ):
            try:
                return await super().execute_activity(input)
            except TemporalCancelledError:
                raise
            except Exception as err:
                _report(info, err)
                raise


def _report(info: activity.Info, error: Exception) -> None:
    summary = f"{type(error).__name__}: {error}"
    if _deserves_an_error(info, error):
        log.error(LAST_ATTEMPT_EVENT, error=summary, exc_info=error)
    else:
        log.warning(RETRY_EVENT, error=summary)


def _deserves_an_error(info: activity.Info, error: Exception) -> bool:
    """Whether this failure ends the activity, or is the fifth of a very patient one."""
    policy = info.retry_policy
    if policy is None:
        return True  # the server did not say: better one alert too many than none
    if isinstance(error, ApplicationError) and error.non_retryable:
        return True
    name = error.type if isinstance(error, ApplicationError) else type(error).__name__
    if name in (policy.non_retryable_error_types or ()):
        return True
    limit = policy.maximum_attempts
    if limit > PATIENT_ATTEMPTS and info.attempt == PATIENT_ATTEMPTS:
        return True
    return 0 < limit <= info.attempt
