"""Histories of real runs replay against today's code: a change that breaks them is caught."""

from pathlib import Path

from hub_common.testing.temporal import replay_directory
from learning.adapters.temporal.workflows import MorningPlanWorkflow

HISTORIES = Path(__file__).parent / "histories"


async def test_recorded_morning_plans_replay() -> None:
    # One approved run, one expired run, both recorded by `make temporal-history`.
    assert await replay_directory(HISTORIES, [MorningPlanWorkflow]) == 2
