import json
from pathlib import Path, PurePosixPath

import pytest

from hub_tools.coverage_gate import (
    CoverageReportError,
    FileCoverage,
    find_violations,
    load_report,
    main,
)


def file_coverage(path: str, covered: int, total: int) -> FileCoverage:
    return FileCoverage(path=PurePosixPath(path), covered=covered, total=total)


def summary(covered: int, total: int, branches: tuple[int, int] = (0, 0)) -> dict[str, object]:
    return {
        "summary": {
            "covered_lines": covered,
            "num_statements": total,
            "covered_branches": branches[0],
            "num_branches": branches[1],
        }
    }


def write_report(directory: Path, files: dict[str, dict[str, object]]) -> Path:
    report = directory / "coverage.json"
    report.write_text(json.dumps({"files": files}), encoding="utf-8")
    return report


def test_passes_when_both_thresholds_are_met_exactly() -> None:
    files = [
        file_coverage("services/trading/src/trading/domain/risk.py", 85, 100),
        file_coverage("services/trading/src/trading/adapters/db.py", 55, 100),
    ]
    assert find_violations(files) == []


def test_reports_domain_below_85_even_when_package_is_above_70() -> None:
    files = [
        file_coverage("services/trading/src/trading/domain/risk.py", 84, 100),
        file_coverage("services/trading/src/trading/adapters/db.py", 100, 100),
    ]
    assert [v.scope for v in find_violations(files)] == ["trading/domain"]


def test_one_package_cannot_hide_behind_another() -> None:
    files = [
        file_coverage("libs/hub_common/src/hub_common/db/engine.py", 1000, 1000),
        file_coverage("services/ops/src/ops/adapters/http.py", 69, 100),
    ]
    assert [v.scope for v in find_violations(files)] == ["ops"]


def test_reports_package_that_has_no_tests_at_all() -> None:
    files = [file_coverage("services/ops/src/ops/adapters/http.py", 0, 10)]
    assert [v.scope for v in find_violations(files)] == ["ops"]


def test_ignores_files_without_executable_statements() -> None:
    assert find_violations([file_coverage("libs/x/src/x/__init__.py", 0, 0)]) == []


def test_load_report_normalizes_windows_paths(tmp_path: Path) -> None:
    report = write_report(tmp_path, {"libs\\a\\src\\a\\m.py": summary(1, 1)})

    assert load_report(report)[0].path == PurePosixPath("libs/a/src/a/m.py")


def test_load_report_adds_branches_to_lines(tmp_path: Path) -> None:
    report = write_report(tmp_path, {"libs/a/src/a/m.py": summary(8, 10, branches=(1, 4))})

    [measured] = load_report(report)

    assert (measured.covered, measured.total) == (9, 14)


@pytest.mark.parametrize("content", ["not json", "[]", '{"files": {"libs/a/src/a/m.py": {}}}'])
def test_load_report_rejects_malformed_report(tmp_path: Path, content: str) -> None:
    report = tmp_path / "coverage.json"
    report.write_text(content, encoding="utf-8")

    with pytest.raises(CoverageReportError):
        load_report(report)


def test_main_returns_0_when_every_scope_passes(tmp_path: Path) -> None:
    report = write_report(tmp_path, {"libs/a/src/a/m.py": summary(10, 10)})

    assert main([str(report)]) == 0


def test_main_returns_2_when_report_is_missing(tmp_path: Path) -> None:
    assert main([str(tmp_path / "coverage.json")]) == 2


def test_main_returns_2_when_report_has_no_files(tmp_path: Path) -> None:
    assert main([str(write_report(tmp_path, {}))]) == 2


def test_main_returns_2_when_no_file_belongs_to_a_package(tmp_path: Path) -> None:
    report = write_report(tmp_path, {"scripts/tool.py": summary(0, 10)})

    assert main([str(report)]) == 2


def test_main_returns_2_without_a_report_argument() -> None:
    assert main([]) == 2


def test_main_returns_1_and_names_the_failing_scope(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    report = write_report(
        tmp_path,
        {
            "services/trading/src/trading/domain/risk.py": summary(84, 100),
            "services/trading/src/trading/adapters/db.py": summary(100, 100),
        },
    )

    assert main([str(report)]) == 1

    output = capsys.readouterr().out
    assert "trading/domain" in output
    assert "84" in output
    assert "85" in output
