"""The autopilot: one fresh session per job, waits out usage limits, stops at the first doubt."""

import json
from collections.abc import Sequence
from dataclasses import dataclass, field
from pathlib import Path

import pytest

from hub_tools.autopilot import (
    DONE,
    MAX_FAILURES,
    Autopilot,
    Job,
    Outcome,
    child_environment,
    claude_command,
    load_jobs,
    read_outcome,
)

JOBS = [Job(name="task-06", model="sonnet", prompt="six"), Job("task-07", "sonnet", "seven")]
RESET = 5_000.0


def done(text: str = f"ok\n{DONE}") -> Outcome:
    return Outcome(session_id="s1", text=text, is_error=False, resets_at=None)


LIMITED = Outcome(session_id="s1", text="usage limit", is_error=True, resets_at=RESET)
BROKEN = Outcome(session_id="s1", text="API error", is_error=True, resets_at=None)


@dataclass
class FakeMachine:
    outcomes: list[Outcome]
    commits: bool = True
    clean: bool = True
    check_ok: bool = True
    branch: str = "p5-observability"
    stop: bool = False
    now: float = 1_000.0
    head: int = 0
    calls: list[tuple[str, str | None]] = field(default_factory=list)
    slept: list[float] = field(default_factory=list)
    reports: list[str] = field(default_factory=list)

    def run_session(self, job: Job, prompt: str, resume: str | None) -> Outcome:  # noqa: ARG002
        self.calls.append((prompt, resume))
        outcome = self.outcomes.pop(0)
        if self.commits and not outcome.is_error:
            self.head += 1
        return outcome

    def git_state(self) -> tuple[str, str, bool]:
        return self.branch, str(self.head), self.clean

    def check(self, job: Job) -> bool:  # noqa: ARG002
        return self.check_ok

    def time(self) -> float:
        return self.now

    def sleep(self, seconds: float) -> None:
        self.slept.append(seconds)
        self.now += seconds

    def stop_requested(self) -> bool:
        return self.stop

    def report(self, message: str) -> None:
        self.reports.append(message)


def test_every_job_gets_a_session_of_its_own() -> None:
    machine = FakeMachine([done(), done()])

    assert Autopilot(machine).run(JOBS) is True

    assert machine.calls == [("six", None), ("seven", None)]


def test_waits_for_the_reset_and_resumes_the_same_session() -> None:
    machine = FakeMachine([LIMITED, done()])

    assert Autopilot(machine).run(JOBS[:1]) is True

    assert machine.now > RESET
    assert machine.calls[1][1] == "s1"


def test_a_long_series_of_limits_is_not_a_failure() -> None:
    machine = FakeMachine([LIMITED] * (MAX_FAILURES + 5) + [done()])

    assert Autopilot(machine).run(JOBS[:1]) is True


def test_other_errors_are_resumed_only_a_few_times() -> None:
    machine = FakeMachine([BROKEN] * 10)

    assert Autopilot(machine).run(JOBS) is False

    assert len(machine.calls) == MAX_FAILURES


def test_a_session_that_ends_without_a_verdict_is_asked_to_go_on() -> None:
    machine = FakeMachine([done("still waiting for the tests"), done()])

    assert Autopilot(machine).run(JOBS[:1]) is True

    assert machine.calls[1][1] == "s1"


def test_a_session_that_stopped_itself_ends_the_run() -> None:
    machine = FakeMachine([done("AUTOPILOT: STOPPED plan contradicts the spec")])

    assert Autopilot(machine).run(JOBS) is False

    assert len(machine.calls) == 1
    assert "plan contradicts the spec" in machine.reports[-1]


@pytest.mark.parametrize(
    "broken", [{"commits": False}, {"clean": False}, {"check_ok": False}], ids=str
)
def test_a_claim_of_success_is_not_believed_without_evidence(broken: dict[str, bool]) -> None:
    machine = FakeMachine([done(), done()])
    for name, value in broken.items():
        setattr(machine, name, value)

    assert Autopilot(machine).run(JOBS) is False

    assert len(machine.calls) <= 1


def test_never_works_on_main() -> None:
    machine = FakeMachine([done()], branch="main")

    assert Autopilot(machine).run(JOBS) is False

    assert machine.calls == []


def test_a_stop_request_is_honoured_between_jobs() -> None:
    machine = FakeMachine([done(), done()], stop=True)

    assert Autopilot(machine).run(JOBS) is False

    assert machine.calls == []


def write_log(path: Path, events: Sequence[object]) -> Path:
    path.write_text("\n".join(json.dumps(e) for e in events) + "\nnot json\n", encoding="utf-8")
    return path


def rate_limit(status: str) -> dict[str, object]:
    return {
        "type": "rate_limit_event",
        "rate_limit_info": {"status": status, "resetsAt": 1798018800, "rateLimitType": "five_hour"},
    }


def result(text: str, *, is_error: bool) -> dict[str, object]:
    return {"type": "result", "session_id": "abc", "result": text, "is_error": is_error}


def test_reads_the_reset_time_of_the_limit_that_ended_the_session(tmp_path: Path) -> None:
    events = [rate_limit("rejected"), result("You've hit your limit", is_error=True)]

    outcome = read_outcome(write_log(tmp_path / "log", events))

    assert outcome == Outcome("abc", "You've hit your limit", is_error=True, resets_at=1798018800)


def test_a_limit_waited_out_inside_the_session_is_not_a_limit(tmp_path: Path) -> None:
    events = [rate_limit("rejected"), rate_limit("allowed"), result(DONE, is_error=False)]

    assert read_outcome(write_log(tmp_path / "log", events)).resets_at is None


def test_a_session_killed_midway_can_still_be_resumed(tmp_path: Path) -> None:
    events = [{"type": "system", "subtype": "init", "session_id": "abc"}]

    outcome = read_outcome(write_log(tmp_path / "log", events))

    assert (outcome.session_id, outcome.is_error) == ("abc", True)


def test_sessions_cannot_push_merge_or_reach_the_exchange() -> None:
    command = claude_command(JOBS[0], "six", resume=None)
    denied = command[command.index("--disallowedTools") + 1].split(",")

    assert {"Bash(git push *)", "Bash(gh *)", "Bash(make trading-*)"} <= set(denied)
    assert command[command.index("--permission-prompts") + 1] == "none"
    assert not any("dangerously" in part or part == "bypassPermissions" for part in command)


def test_a_push_that_slips_through_the_rules_has_nowhere_to_go() -> None:
    env = child_environment({"PATH": "/bin", "GH_TOKEN": "real"})

    assert env["GIT_CONFIG_KEY_0"] == "remote.origin.pushurl"
    assert "github" not in env["GIT_CONFIG_VALUE_0"]
    assert env["GH_TOKEN"] != "real"


def test_jobs_are_read_in_order_with_the_common_rules(tmp_path: Path) -> None:
    (tmp_path / "common.md").write_text("RULES\n", encoding="utf-8")
    phase = tmp_path / "p5"
    phase.mkdir()
    (phase / "task-07.md").write_text("model: sonnet\n\nSeven\n", encoding="utf-8")
    (phase / "task-06.md").write_text("model: opus\n\nSix\n", encoding="utf-8")

    jobs = load_jobs(phase)

    assert [(job.name, job.model) for job in jobs] == [("task-06", "opus"), ("task-07", "sonnet")]
    assert jobs[0].prompt.index("Six") < jobs[0].prompt.index("RULES")
