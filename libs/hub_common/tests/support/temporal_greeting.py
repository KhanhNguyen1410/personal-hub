"""A trivial workflow and activity for the tests of the shared worker and replay helpers."""

from datetime import timedelta

from temporalio import activity, workflow

from hub_common.temporal.retry import NO_RETRY

ACTIVITY_TIMEOUT = timedelta(seconds=5)


@activity.defn
async def compose_greeting(name: str) -> str:
    return f"hello {name}"


@workflow.defn
class GreetingWorkflow:
    @workflow.run
    async def run(self, name: str) -> str:
        return await workflow.execute_activity(
            compose_greeting,
            name,
            start_to_close_timeout=ACTIVITY_TIMEOUT,
            retry_policy=NO_RETRY,
        )
