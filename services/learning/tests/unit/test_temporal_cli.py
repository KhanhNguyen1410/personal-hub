"""The manual morning-plan command."""

from datetime import UTC, datetime, timedelta, timezone

import pytest

from learning.adapters.temporal.cli import build_parser, manual_workflow_id


def test_manual_id_is_the_schedule_id_with_a_utc_stamp() -> None:
    now = datetime(2026, 12, 22, 7, 5, 9, tzinfo=timezone(timedelta(hours=7)))

    assert manual_workflow_id(now) == "learning.morning-plan.manual-20261222T000509Z"


def test_run_now_is_the_only_command() -> None:
    assert build_parser().parse_args(["run-now"]).command == "run-now"
    with pytest.raises(SystemExit):
        build_parser().parse_args(["run-later"])


def test_utc_input_keeps_its_time() -> None:
    stamp = manual_workflow_id(datetime(2026, 1, 2, 3, 4, 5, tzinfo=UTC))

    assert stamp.endswith("20260102T030405Z")
