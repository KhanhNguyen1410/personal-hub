"""Work through approved plan tasks unattended: one fresh `claude -p` session per task.

The sessions do the work; this program decides, from evidence and not from what a session says,
whether the next one may start. It never pushes and stops at the first doubt.
Usage: docs/runbooks/autopilot.md.
"""

import fcntl
import json
import os
import re
import subprocess
import sys
import time
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path
from typing import Any, Final, Protocol

DONE: Final = "AUTOPILOT: DONE"
STOPPED: Final = re.compile(r"AUTOPILOT: STOPPED.*")
MAX_FAILURES: Final = 3
FAILURE_WAIT_SECONDS: Final = 300
# Used when a limit does not say when it ends.
UNKNOWN_RESET_SECONDS: Final = 1800
RESET_MARGIN_SECONDS: Final = 60
STATE_DIR: Final = Path("var/autopilot")
PROTECTED_BRANCHES: Final = frozenset({"main", "HEAD", ""})
CONTINUE: Final = (
    "Tiếp tục đúng công việc đang dở, theo các giới hạn đã nêu ở đầu phiên. Kiểm `git status` và "
    "docs/progress.md trước. Kết thúc bằng dòng AUTOPILOT: DONE hoặc AUTOPILOT: STOPPED <lý do>."
)
DENIED_TOOLS: Final = (
    "Bash(git push)",
    "Bash(git push *)",
    "Bash(gh *)",
    "Bash(git merge *)",
    "Bash(git switch *)",
    "Bash(make trading-*)",
    "Bash(make up *trading-worker*)",
    "Bash(make telegram-smoke *)",
    "Bash(make db-reset *)",
)


@dataclass(frozen=True, slots=True)
class Job:
    name: str
    model: str
    prompt: str


@dataclass(frozen=True, slots=True)
class Outcome:
    """How a session ended. `resets_at` is set only when a usage limit ended it."""

    session_id: str | None
    text: str
    is_error: bool
    resets_at: float | None


class Machine(Protocol):
    """Everything outside this program."""

    def run_session(self, job: Job, prompt: str, resume: str | None) -> Outcome: ...

    def git_state(self) -> tuple[str, str, bool]:
        """Branch, commit, and whether the working tree is clean."""
        ...

    def check(self, job: Job) -> bool: ...

    def time(self) -> float: ...

    def sleep(self, seconds: float) -> None: ...

    def stop_requested(self) -> bool: ...

    def report(self, message: str) -> None: ...


class Autopilot:
    def __init__(self, machine: Machine) -> None:
        self._machine = machine

    def run(self, jobs: Sequence[Job]) -> bool:
        """Run the jobs in order; False as soon as one is not proven done."""
        for job in jobs:
            if self._machine.stop_requested():
                self._machine.report(f"{job.name}: not started, a stop was requested")
                return False
            problem = self._run_job(job)
            if problem:
                self._machine.report(f"{job.name}: STOPPED, {problem}")
                return False
            self._machine.report(f"{job.name}: done and checked")
        self._machine.report("all jobs done")
        return True

    def _run_job(self, job: Job) -> str | None:
        """The reason to stop, or None."""
        branch, before, clean = self._machine.git_state()
        if branch in PROTECTED_BRANCHES:
            return f"refusing to work on branch {branch!r}"
        if not clean:
            return "the working tree is not clean"
        self._machine.report(f"{job.name}: started on {branch}")
        return self._converse(job) or self._verify(job, branch, before)

    def _converse(self, job: Job) -> str | None:
        prompt, resume, failures = job.prompt, None, 0
        while failures < MAX_FAILURES:
            outcome = self._machine.run_session(job, prompt, resume)
            if outcome.resets_at is not None:
                self._wait_for_reset(job, outcome.resets_at)
            elif outcome.is_error:
                failures += 1
                self._machine.report(f"{job.name}: session error: {outcome.text[:200]}")
                self._machine.sleep(FAILURE_WAIT_SECONDS)
            elif stopped := STOPPED.search(outcome.text):
                return stopped.group()
            elif DONE in outcome.text:
                return None
            else:
                failures += 1
            if outcome.session_id:
                prompt, resume = CONTINUE, outcome.session_id
        return f"no result after {MAX_FAILURES} failed or unfinished sessions"

    def _wait_for_reset(self, job: Job, resets_at: float) -> None:
        until = datetime.fromtimestamp(resets_at, tz=UTC).astimezone()
        self._machine.report(f"{job.name}: usage limit, waiting until {until:%d/%m %H:%M}")
        remaining = max(resets_at - self._machine.time(), 0)
        self._machine.sleep(remaining + RESET_MARGIN_SECONDS)

    def _verify(self, job: Job, branch: str, before: str) -> str | None:
        now_branch, after, clean = self._machine.git_state()
        if now_branch != branch:
            return f"the session left branch {branch}"
        if after == before:
            return "the session says done but committed nothing"
        if not clean:
            return "the session left uncommitted changes"
        self._machine.report(f"{job.name}: running make check")
        return None if self._machine.check(job) else "make check failed"


def load_jobs(directory: Path) -> list[Job]:
    """One job per `<name>.md`: a line `model: <model>`, then the prompt; `../common.md` follows."""
    common = (directory.parent / "common.md").read_text(encoding="utf-8")
    jobs = []
    for path in sorted(directory.glob("*.md")):
        header, _, body = path.read_text(encoding="utf-8").partition("\n")
        model = header.removeprefix("model:").strip()
        jobs.append(Job(name=path.stem, model=model, prompt=f"{body.strip()}\n\n{common}"))
    return jobs


def claude_command(job: Job, prompt: str, *, resume: str | None) -> list[str]:
    return [
        *("claude", "-p", prompt),
        *("--model", job.model),
        # A classifier replaces the prompts; what would still ask a person is refused, not awaited.
        *("--permission-mode", "auto", "--permission-prompts", "none"),
        *("--disallowedTools", ",".join(DENIED_TOOLS)),
        *("--output-format", "stream-json", "--verbose"),
        *(("--resume", resume) if resume else ()),
    ]


def child_environment(environ: Mapping[str, str]) -> dict[str, str]:
    return {
        **environ,
        # Wait and retry inside the session when the API is overloaded or a limit is reached.
        "CLAUDE_CODE_RETRY_WATCHDOG": "1",
        "CLAUDE_CODE_PRINT_BG_WAIT_CEILING_MS": "3600000",
        # WATCH: luật chặn so theo chữ, `git -C . push` lọt được. Đổi địa chỉ push và token của
        # gh để lệnh lọt qua cũng không tới được GitHub.
        "GIT_CONFIG_COUNT": "1",
        "GIT_CONFIG_KEY_0": "remote.origin.pushurl",
        "GIT_CONFIG_VALUE_0": "/nonexistent/autopilot-never-pushes",
        "GH_TOKEN": "autopilot-has-no-access",
    }


def read_outcome(log: Path) -> Outcome:
    """The end of a session, from its `stream-json` log."""
    session_id, text, is_error, resets_at = None, "the session ended without a result", True, None
    for line in log.read_text(encoding="utf-8").splitlines():
        try:
            event: dict[str, Any] = json.loads(line)
        except json.JSONDecodeError:
            continue
        session_id = event.get("session_id") or session_id
        if event.get("type") == "rate_limit_event":
            info = event["rate_limit_info"]
            resets_at = info.get("resetsAt") if info.get("status") == "rejected" else None
        elif event.get("type") == "result":
            text, is_error = str(event.get("result") or ""), bool(event.get("is_error"))
    if is_error and resets_at is None and re.search(r"(usage|session|weekly) limit", text):
        resets_at = time.time() + UNKNOWN_RESET_SECONDS
    return Outcome(session_id, text, is_error=is_error, resets_at=resets_at if is_error else None)


class LocalMachine:
    """The real thing: `claude`, git, make, and files under `var/autopilot/`."""

    def run_session(self, job: Job, prompt: str, resume: str | None) -> Outcome:
        log = STATE_DIR / f"{job.name}-{datetime.now(UTC):%Y%m%dT%H%M%S}.jsonl"
        self.report(f"{job.name}: session {'resumed' if resume else 'started'}, log {log}")
        with log.open("wb") as output:
            subprocess.run(  # fixed program, prompts come from the repository
                claude_command(job, prompt, resume=resume),
                stdin=subprocess.DEVNULL,
                stdout=output,
                stderr=subprocess.STDOUT,
                env=child_environment(os.environ),
                check=False,
            )
        return read_outcome(log)

    def git_state(self) -> tuple[str, str, bool]:
        branch = _git("rev-parse", "--abbrev-ref", "HEAD")
        return branch, _git("rev-parse", "HEAD"), not _git("status", "--porcelain")

    def check(self, job: Job) -> bool:
        with (STATE_DIR / f"{job.name}-check.log").open("wb") as output:
            done = subprocess.run(
                ["make", "check"], stdout=output, stderr=subprocess.STDOUT, check=False
            )
        return done.returncode == 0

    def time(self) -> float:
        return time.time()

    def sleep(self, seconds: float) -> None:
        # Wall clock, in short steps: a laptop that slept must not wait the lost hours again.
        until = time.time() + seconds
        while (left := until - time.time()) > 0:
            time.sleep(min(left, RESET_MARGIN_SECONDS))

    def stop_requested(self) -> bool:
        return (STATE_DIR / "STOP").exists()

    def report(self, message: str) -> None:
        line = f"{datetime.now().astimezone():%Y-%m-%d %H:%M:%S} {message}\n"
        with (STATE_DIR / "autopilot.log").open("a", encoding="utf-8") as log:
            log.write(line)
        sys.stdout.write(line)
        sys.stdout.flush()


def _git(*args: str) -> str:
    done = subprocess.run(["git", *args], capture_output=True, text=True, check=True)
    return done.stdout.strip()


def main(argv: Sequence[str]) -> int:
    """`python -m hub_tools.autopilot docs/autopilot/p5 [job ...]`."""
    directory, *names = argv
    jobs = [job for job in load_jobs(Path(directory)) if not names or job.name in names]
    if not jobs:
        sys.stderr.write(f"no matching job in {directory}\n")
        return 2
    STATE_DIR.mkdir(parents=True, exist_ok=True)
    with (STATE_DIR / "lock").open("w") as lock:
        try:
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            sys.stderr.write("another autopilot is running\n")
            return 2
        return 0 if Autopilot(LocalMachine()).run(jobs) else 1


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
