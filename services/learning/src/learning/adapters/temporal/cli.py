"""`python -m learning.adapters.temporal.cli run-now`: start a morning plan right away."""

import argparse
import asyncio
import sys
from collections.abc import Sequence
from datetime import UTC, datetime

from hub_common.temporal import TemporalSettings, TemporalUnavailable, connect
from learning.adapters.temporal.schedule import SCHEDULE_ID
from learning.adapters.temporal.workflows import TASK_QUEUE, MorningPlanOptions, MorningPlanWorkflow
from learning.settings import LearningSettings


def manual_workflow_id(now: datetime) -> str:
    return f"{SCHEDULE_ID}.manual-{now.astimezone(UTC):%Y%m%dT%H%M%SZ}"


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="learning.adapters.temporal.cli")
    commands = parser.add_subparsers(dest="command", required=True)
    commands.add_parser("run-now", help="start the morning plan now and print its workflow id")
    return parser


async def run_now() -> str:
    settings = LearningSettings()
    client = await connect(TemporalSettings())
    workflow_id = manual_workflow_id(datetime.now(UTC))
    await client.start_workflow(
        MorningPlanWorkflow.run,
        MorningPlanOptions(approval_ttl_seconds=settings.morning_approval_ttl_seconds),
        id=workflow_id,
        task_queue=TASK_QUEUE,
    )
    return workflow_id


def main(argv: Sequence[str] | None = None) -> int:
    build_parser().parse_args(argv)
    try:
        workflow_id = asyncio.run(run_now())
    except TemporalUnavailable as err:
        print(f"error: {err}", file=sys.stderr)  # noqa: T201
        return 1
    print(workflow_id)  # noqa: T201
    return 0


if __name__ == "__main__":
    sys.exit(main())
