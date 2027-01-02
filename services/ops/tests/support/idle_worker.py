"""A workflow and an activity that do nothing, for tests about who polls.

In a module of its own: the Temporal sandbox imports the module of a workflow by name, and a test
file has none it can find.
"""

from temporalio import activity, workflow


@workflow.defn
class Idle:
    @workflow.run
    async def run(self) -> None:
        return


@activity.defn
async def nothing() -> None:
    return
