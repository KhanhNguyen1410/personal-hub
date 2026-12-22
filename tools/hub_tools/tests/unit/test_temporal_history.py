"""`make temporal-history`: save the history of a finished workflow for replay tests."""

import json
import subprocess
from pathlib import Path

import pytest

from hub_tools.temporal_history import HistoryError, Runner, history_command, main, save_history

STARTED = {"eventId": "1", "eventType": "EVENT_TYPE_WORKFLOW_EXECUTION_STARTED"}
COMPLETED = {"eventId": "9", "eventType": "EVENT_TYPE_WORKFLOW_EXECUTION_COMPLETED"}


def runner(stdout: str, returncode: int = 0) -> Runner:
    def run(args: list[str], **_: object) -> subprocess.CompletedProcess[str]:
        return subprocess.CompletedProcess(args, returncode, stdout=stdout, stderr="boom")

    return run


def test_command_runs_the_temporal_cli_of_admin_tools() -> None:
    command = history_command("learning.morning-plan.manual-1")

    assert command[-8:] == [
        "workflow",
        "show",
        "--workflow-id",
        "learning.morning-plan.manual-1",
        "--namespace",
        "hub",
        "--output",
        "json",
    ]
    assert "temporal-namespace" in command


def test_finished_history_is_saved_pretty(tmp_path: Path) -> None:
    out = tmp_path / "h.json"

    save_history("wf", out, run=runner(json.dumps({"events": [STARTED, COMPLETED]})))

    assert json.loads(out.read_text(encoding="utf-8"))["events"][-1] == COMPLETED


def test_running_workflow_is_refused(tmp_path: Path) -> None:
    with pytest.raises(HistoryError, match="not finished"):
        save_history("wf", tmp_path / "h.json", run=runner(json.dumps({"events": [STARTED]})))


def test_cli_failure_is_reported(tmp_path: Path) -> None:
    with pytest.raises(HistoryError, match="boom"):
        save_history("wf", tmp_path / "h.json", run=runner("", returncode=1))


def test_main_needs_both_arguments(capsys: pytest.CaptureFixture[str]) -> None:
    assert main(["--wf", "x"]) == 2
    assert "out" in capsys.readouterr().err
