import json
import shutil
import subprocess
import sys
import tomllib
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[4]


def coverage(project: Path, *args: str) -> None:
    subprocess.run([sys.executable, "-m", "coverage", *args], cwd=project, check=True)


def test_module_that_no_test_imports_still_appears_in_the_report(tmp_path: Path) -> None:
    shutil.copy(REPO_ROOT / "pyproject.toml", tmp_path)
    package = tmp_path / "libs/demo/src/demo"
    package.mkdir(parents=True)
    (tmp_path / "tools").mkdir()
    (package / "__init__.py").write_text("", encoding="utf-8")
    (package / "forgotten.py").write_text("VALUE = 1\n", encoding="utf-8")
    (tmp_path / "noop.py").write_text("", encoding="utf-8")

    coverage(tmp_path, "run", "noop.py")
    coverage(tmp_path, "json", "-o", "report.json")

    report = json.loads((tmp_path / "report.json").read_text(encoding="utf-8"))
    assert "libs/demo/src/demo/forgotten.py" in report["files"]


def test_service_module_that_no_test_imports_appears_in_the_report(tmp_path: Path) -> None:
    shutil.copy(REPO_ROOT / "pyproject.toml", tmp_path)
    package = tmp_path / "services/demo/src/demo"
    package.mkdir(parents=True)
    (package / "__init__.py").write_text("", encoding="utf-8")
    (package / "forgotten.py").write_text("VALUE = 1\n", encoding="utf-8")
    (tmp_path / "noop.py").write_text("", encoding="utf-8")

    coverage(tmp_path, "run", "noop.py")
    coverage(tmp_path, "json", "-o", "report.json")

    report = json.loads((tmp_path / "report.json").read_text(encoding="utf-8"))
    assert "services/demo/src/demo/forgotten.py" in report["files"]


def test_tests_of_a_service_are_collected(tmp_path: Path) -> None:
    shutil.copy(REPO_ROOT / "pyproject.toml", tmp_path)
    tests = tmp_path / "services/demo/tests"
    tests.mkdir(parents=True)
    (tmp_path / "libs").mkdir()
    (tests / "test_demo.py").write_text("def test_demo() -> None: ...\n", encoding="utf-8")

    collected = subprocess.run(
        [sys.executable, "-m", "pytest", "--collect-only", "-q"],
        cwd=tmp_path,
        check=False,
        capture_output=True,
        text=True,
    )

    assert "services/demo/tests/test_demo.py" in collected.stdout


def test_services_are_workspace_members() -> None:
    project = tomllib.loads((REPO_ROOT / "pyproject.toml").read_text(encoding="utf-8"))
    assert "services/*" in project["tool"]["uv"]["workspace"]["members"]
