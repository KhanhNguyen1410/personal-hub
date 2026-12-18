"""Hooks that Claude Code runs around tool calls (spec §11.7e)."""

import io
import json
import subprocess
import sys
from pathlib import Path
from typing import Any

import pytest

from hub_tools.hooks import after_edit, verifier_guard
from hub_tools.hooks.after_edit import package_root

HOOK_TIMEOUT_SECONDS = 60
MAX_REPORT_LINES = 30


def run_hook(
    module: str, payload: dict[str, Any], cwd: Path | None = None
) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        [sys.executable, "-m", f"hub_tools.hooks.{module}"],
        input=json.dumps(payload),
        capture_output=True,
        text=True,
        timeout=HOOK_TIMEOUT_SECONDS,
        cwd=cwd,
        check=False,
    )


@pytest.mark.parametrize(
    "command", ["make test", "make test s=core", "make check", "make web-check", "make test-unit"]
)
def test_verifier_guard_allows_listed_make_targets(command: str) -> None:
    assert run_hook("verifier_guard", {"tool_input": {"command": command}}).returncode == 0


@pytest.mark.parametrize(
    "command",
    [
        "make db-reset",
        "make test; rm -rf x",
        "make test && touch x",
        "make test s=core | tail",
        "touch x",
        "make  test",
        "make test s=../x",
        "make test\ntouch x",
    ],
)
def test_verifier_guard_blocks_everything_else(command: str) -> None:
    result = run_hook("verifier_guard", {"tool_input": {"command": command}})

    assert result.returncode == 2
    assert "verifier may only run" in result.stderr


def test_verifier_guard_blocks_malformed_input() -> None:
    result = subprocess.run(
        [sys.executable, "-m", "hub_tools.hooks.verifier_guard"],
        input="not json",
        capture_output=True,
        text=True,
        timeout=10,
        check=False,
    )

    assert result.returncode == 2


def test_package_root_finds_owning_package(tmp_path: Path) -> None:
    file = tmp_path / "services" / "core" / "src" / "core" / "x.py"

    assert package_root(file, tmp_path) == tmp_path / "services" / "core"


@pytest.mark.parametrize("relative", ["scripts/x.py", "docs/x.py", "services/x.py"])
def test_package_root_is_none_outside_packages(tmp_path: Path, relative: str) -> None:
    assert package_root(tmp_path / relative, tmp_path) is None


def test_after_edit_ignores_non_python_files(tmp_path: Path) -> None:
    result = run_hook("after_edit", {"tool_input": {"file_path": str(tmp_path / "a.md")}})

    assert result.returncode == 0
    assert result.stderr == ""


def test_after_edit_ignores_files_outside_the_repo(tmp_path: Path) -> None:
    result = run_hook("after_edit", {"tool_input": {"file_path": str(tmp_path / "a.py")}})

    assert result.returncode == 0


def test_after_edit_reports_ruff_errors_in_at_most_30_lines() -> None:
    repo = Path(__file__).parents[4]
    broken = repo / "tools" / "hub_tools" / "src" / "hub_tools" / "_tmp_broken.py"
    lines = [f"x{i} = undefined_{i}" for i in range(80)]
    broken.write_text("\n".join(lines) + "\n", encoding="utf-8")
    try:
        result = run_hook("after_edit", {"tool_input": {"file_path": str(broken)}})
    finally:
        broken.unlink()

    assert result.returncode == 2
    assert "F821" in result.stderr
    assert len(result.stderr.splitlines()) <= MAX_REPORT_LINES


# In-process tests: the subprocess tests above prove the entry point, these are what coverage sees.
def feed(monkeypatch: pytest.MonkeyPatch, payload: str) -> None:
    monkeypatch.setattr(sys, "stdin", io.StringIO(payload))


@pytest.mark.parametrize(
    ("command", "expected"), [("make test", True), ("make test s=core", True), ("rm x", False)]
)
def test_is_allowed(command: str, *, expected: bool) -> None:
    assert verifier_guard.is_allowed(command) is expected


def test_guard_main_blocks_non_string_command(monkeypatch: pytest.MonkeyPatch) -> None:
    feed(monkeypatch, json.dumps({"tool_input": {"command": ["make", "test"]}}))

    assert verifier_guard.main() == verifier_guard.BLOCKED_EXIT_CODE


def test_guard_main_allows_listed_command(monkeypatch: pytest.MonkeyPatch) -> None:
    feed(monkeypatch, json.dumps({"tool_input": {"command": "make check"}}))

    assert verifier_guard.main() == 0


@pytest.fixture
def mini_repo(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    unit = tmp_path / "libs" / "pkg" / "tests" / "unit"
    unit.mkdir(parents=True)
    monkeypatch.setattr(after_edit, "REPO", tmp_path)
    return tmp_path


def edit(monkeypatch: pytest.MonkeyPatch, file: Path) -> int:
    feed(monkeypatch, json.dumps({"tool_input": {"file_path": str(file)}}))
    return after_edit.main()


def test_after_edit_is_silent_when_lint_and_tests_pass(
    mini_repo: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    (mini_repo / "libs/pkg/tests/unit/test_ok.py").write_text("def test_ok():\n    assert True\n")
    module = mini_repo / "libs/pkg/src/pkg.py"
    module.parent.mkdir(parents=True)
    module.write_text("VALUE = 1\n")

    assert edit(monkeypatch, module) == 0
    assert capsys.readouterr().err == ""


def test_after_edit_fixes_unused_imports_silently(
    mini_repo: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    module = mini_repo / "libs/pkg/src/pkg.py"
    module.parent.mkdir(parents=True)
    module.write_text("import os\nVALUE = 1\n")

    assert edit(monkeypatch, module) == 0
    assert "import os" not in module.read_text()


def test_after_edit_reports_failing_unit_test(
    mini_repo: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    bad_test = mini_repo / "libs/pkg/tests/unit/test_bad.py"
    bad_test.write_text("def test_bad():\n    assert 1 == 2\n")
    module = mini_repo / "libs/pkg/src/pkg.py"
    module.parent.mkdir(parents=True)
    module.write_text("VALUE = 1\n")

    assert edit(monkeypatch, module) == after_edit.FAILED_EXIT_CODE
    assert "test_bad" in capsys.readouterr().err


def test_after_edit_reports_a_timeout(
    mini_repo: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    module = mini_repo / "libs/pkg/src/pkg.py"
    module.parent.mkdir(parents=True)
    module.write_text("VALUE = 1\n")
    monkeypatch.setattr(after_edit, "STEP_TIMEOUT_SECONDS", 0.001)

    assert edit(monkeypatch, module) == after_edit.FAILED_EXIT_CODE
    assert "timed out" in capsys.readouterr().err


def test_after_edit_ignores_malformed_input(monkeypatch: pytest.MonkeyPatch) -> None:
    feed(monkeypatch, "{}")

    assert after_edit.main() == 0
