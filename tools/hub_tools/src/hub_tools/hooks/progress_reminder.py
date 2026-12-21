"""Stop hook: remind to update `docs/progress.md` when code changed but the log did not.

Only reminds (a `systemMessage`), never blocks: blocking would make Claude spend another turn
every time it stops, which costs quota (spec §11.7). Any git failure stays silent.
"""

import json
import subprocess
import sys
from pathlib import Path

PROGRESS_FILE = "docs/progress.md"
CODE_DIRS = ("services/", "libs/", "web/", "deploy/", "infra/", "tools/")
GIT_TIMEOUT_SECONDS = 10
# `git status --porcelain` line: two status letters, a space, then the path.
PATH_OFFSET = 3
REMINDER = f"Chưa cập nhật {PROGRESS_FILE} cho thay đổi này (spec §11.5)."


def changed_paths(repo: Path) -> list[str] | None:
    """Paths changed in the working tree (tracked or not), or None when git cannot tell."""
    try:
        result = subprocess.run(
            ["git", "status", "--porcelain", "--untracked-files=all"],
            cwd=repo,
            capture_output=True,
            text=True,
            timeout=GIT_TIMEOUT_SECONDS,
            check=True,
        )
    except subprocess.CalledProcessError, subprocess.TimeoutExpired, OSError:
        return None
    # LEARN: đổi tên hiện là "cũ -> mới"; lấy tên mới vì đó là file đang tồn tại.
    return [line[PATH_OFFSET:].split(" -> ")[-1] for line in result.stdout.splitlines()]


def needs_reminder(paths: list[str]) -> bool:
    touched_code = any(path.startswith(CODE_DIRS) for path in paths)
    return touched_code and PROGRESS_FILE not in paths


def main() -> int:
    try:
        cwd = Path(json.load(sys.stdin).get("cwd") or Path.cwd())
    except ValueError, AttributeError:
        cwd = Path.cwd()
    paths = changed_paths(cwd)
    if paths is not None and needs_reminder(paths):
        sys.stdout.write(json.dumps({"systemMessage": REMINDER}, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    sys.exit(main())
