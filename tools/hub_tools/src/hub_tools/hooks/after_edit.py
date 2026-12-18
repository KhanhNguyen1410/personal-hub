"""PostToolUse hook: after Claude edits a .py file, lint it and run its package's unit tests.

Success prints nothing, so a green edit costs no tokens. Failure exits 2 with at most 30 lines
on stderr, which Claude Code feeds back to the model.
"""

import json
import subprocess
import sys
from pathlib import Path

REPO = Path(__file__).parents[5]
PACKAGE_PARENTS = ("libs", "tools", "services")
STEP_TIMEOUT_SECONDS = 60
MAX_REPORT_LINES = 30
FAILED_EXIT_CODE = 2
PYTEST_NO_TESTS_COLLECTED = 5


def package_root(path: Path, repo: Path) -> Path | None:
    """Return `libs/<x>`, `tools/<x>` or `services/<x>` that contains `path`, if any."""
    try:
        parts = path.relative_to(repo).parts
    except ValueError:
        return None
    if len(parts) > 2 and parts[0] in PACKAGE_PARENTS:  # noqa: PLR2004
        return repo / parts[0] / parts[1]
    return None


def run_step(command: list[str], ok_codes: tuple[int, ...] = (0,)) -> str | None:
    """Run one command; return its output if it failed, else None."""
    try:
        result = subprocess.run(
            command,
            capture_output=True,
            text=True,
            timeout=STEP_TIMEOUT_SECONDS,
            cwd=REPO,
            check=False,
        )
    except subprocess.TimeoutExpired:
        return f"timed out after {STEP_TIMEOUT_SECONDS}s: {' '.join(command)}"
    return None if result.returncode in ok_codes else result.stdout + result.stderr


def check(file: Path) -> str | None:
    python = [sys.executable, "-m"]
    # --fix first: unused imports and format are repaired silently; only what is left is reported.
    run_step([*python, "ruff", "format", str(file)])
    lint = run_step([*python, "ruff", "check", "--fix", "--output-format=concise", str(file)])
    if lint:
        return lint
    root = package_root(file, REPO)
    unit_tests = root / "tests" / "unit" if root else None
    if unit_tests is None or not unit_tests.is_dir():
        return None
    return run_step(
        [
            *python,
            "pytest",
            "-q",
            "--tb=line",
            "-x",
            "-m",
            "not integration and not smoke",
            str(unit_tests),
        ],
        # WATCH: pytest thoát mã 5 khi thư mục chưa có test nào; đó không phải lỗi của lần sửa này.
        ok_codes=(0, PYTEST_NO_TESTS_COLLECTED),
    )


def main() -> int:
    try:
        file = Path(json.load(sys.stdin)["tool_input"]["file_path"])
    except ValueError, KeyError, TypeError:
        return 0
    if file.suffix != ".py" or not file.is_relative_to(REPO) or not file.is_file():
        return 0
    report = check(file)
    if report is None:
        return 0
    sys.stderr.write("\n".join(report.strip().splitlines()[:MAX_REPORT_LINES]) + "\n")
    return FAILED_EXIT_CODE


if __name__ == "__main__":
    sys.exit(main())
