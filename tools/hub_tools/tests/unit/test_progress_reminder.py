"""Stop hook that reminds to update `docs/progress.md` (spec §11.5, §11.6)."""

import json
import subprocess
import sys
from pathlib import Path

import pytest

HOOK_TIMEOUT_SECONDS = 30
REMINDER = "docs/progress.md"


def git(repo: Path, *args: str) -> None:
    subprocess.run(["git", *args], cwd=repo, check=True, capture_output=True, timeout=30)


def write(repo: Path, relative: str, text: str = "x\n") -> None:
    path = repo / relative
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")


def run_reminder(cwd: Path) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        [sys.executable, "-m", "hub_tools.hooks.progress_reminder"],
        input=json.dumps({"cwd": str(cwd), "hook_event_name": "Stop"}),
        capture_output=True,
        text=True,
        timeout=HOOK_TIMEOUT_SECONDS,
        cwd=cwd,
        check=False,
    )


@pytest.fixture
def tmp_git_repo(tmp_path: Path) -> Path:
    git(tmp_path, "init", "-q")
    git(tmp_path, "config", "user.email", "test@example.invalid")
    git(tmp_path, "config", "user.name", "test")
    write(tmp_path, "docs/progress.md", "# log\n")
    write(tmp_path, "services/core/a.py")
    git(tmp_path, "add", ".")
    git(tmp_path, "commit", "-q", "-m", "init")
    return tmp_path


def test_reminds_when_code_changed_but_progress_did_not(tmp_git_repo: Path) -> None:
    write(tmp_git_repo, "services/core/a.py", "changed\n")

    result = run_reminder(tmp_git_repo)

    assert result.returncode == 0
    assert REMINDER in json.loads(result.stdout)["systemMessage"]


def test_reminds_for_new_untracked_code(tmp_git_repo: Path) -> None:
    write(tmp_git_repo, "libs/hub_common/new.py")

    result = run_reminder(tmp_git_repo)

    assert REMINDER in json.loads(result.stdout)["systemMessage"]


def test_silent_when_progress_changed_too(tmp_git_repo: Path) -> None:
    write(tmp_git_repo, "services/core/a.py", "changed\n")
    write(tmp_git_repo, "docs/progress.md", "# log\nnew entry\n")

    result = run_reminder(tmp_git_repo)

    assert (result.returncode, result.stdout) == (0, "")


def test_silent_when_only_docs_changed(tmp_git_repo: Path) -> None:
    write(tmp_git_repo, "docs/plan-p3.md")

    result = run_reminder(tmp_git_repo)

    assert (result.returncode, result.stdout) == (0, "")


def test_silent_when_git_fails(tmp_path: Path) -> None:
    result = run_reminder(tmp_path)

    assert (result.returncode, result.stdout) == (0, "")
