import json
import shutil
import subprocess
import sys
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
