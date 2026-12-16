"""Fail the build when a package, or its ``domain/`` layer, is not covered enough."""

import json
import sys
from collections.abc import Iterable, Sequence
from dataclasses import dataclass
from pathlib import Path, PurePosixPath
from typing import Final

DOMAIN_MINIMUM: Final = 85
PACKAGE_MINIMUM: Final = 70


class CoverageReportError(Exception):
    """The coverage report cannot be used to judge the code."""


# LEARN: frozen + slots + kw_only cho một value object bất biến, không gọi nhầm thứ tự tham số.
# JAVA≈: record.
@dataclass(frozen=True, slots=True, kw_only=True)
class FileCoverage:
    path: PurePosixPath
    covered: int
    total: int


@dataclass(frozen=True, slots=True, kw_only=True)
class Violation:
    scope: str
    covered: int
    total: int
    minimum: int


def _package_parts(path: PurePosixPath) -> tuple[str, ...]:
    """Return the parts after ``src/``, or nothing for a file outside a package."""
    if "src" not in path.parts:
        return ()
    return path.parts[path.parts.index("src") + 1 :]


def _parse_file(name: str, data: dict[str, dict[str, int]]) -> FileCoverage:
    summary = data["summary"]
    return FileCoverage(
        # WATCH: coverage.py trên Windows ghi đường dẫn bằng "\".
        path=PurePosixPath(name.replace("\\", "/")),
        covered=summary["covered_lines"] + summary["covered_branches"],
        total=summary["num_statements"] + summary["num_branches"],
    )


def load_report(report: Path) -> list[FileCoverage]:
    """Read a ``coverage json`` report, raising ``CoverageReportError`` if it is unusable."""
    try:
        document = json.loads(report.read_text(encoding="utf-8"))
        files = [_parse_file(name, data) for name, data in document["files"].items()]
    except (OSError, ValueError, KeyError, TypeError, AttributeError) as error:
        message = f"cannot read {report}: {error!r}"
        raise CoverageReportError(message) from error
    # WATCH: report không đo được package nào mà vẫn "đạt" là gate xanh giả.
    if not any(_package_parts(file.path) for file in files):
        message = f"{report} has no file under src/"
        raise CoverageReportError(message)
    return files


def _scopes(path: PurePosixPath) -> list[tuple[str, int]]:
    """List the thresholds that apply to one file as (scope, minimum)."""
    parts = _package_parts(path)
    if not parts:
        return []
    scopes = [(parts[0], PACKAGE_MINIMUM)]
    if "domain" in parts[1:-1]:
        scopes.append((f"{parts[0]}/domain", DOMAIN_MINIMUM))
    return scopes


def find_violations(files: Iterable[FileCoverage]) -> list[Violation]:
    totals: dict[tuple[str, int], tuple[int, int]] = {}
    for file in files:
        for scope in _scopes(file.path):
            covered, total = totals.get(scope, (0, 0))
            totals[scope] = (covered + file.covered, total + file.total)
    # LEARN: so sánh bằng số nguyên để đúng ngưỡng (85/100) không bị sai số float.
    return [
        Violation(scope=scope, covered=covered, total=total, minimum=minimum)
        for (scope, minimum), (covered, total) in sorted(totals.items())
        if covered * 100 < minimum * total
    ]


def _describe(violation: Violation) -> str:
    percent = violation.covered * 100 // violation.total
    return (
        f"FAIL {violation.scope}: {percent}% covered "
        f"({violation.covered}/{violation.total}), minimum {violation.minimum}%\n"
    )


def main(argv: Sequence[str]) -> int:
    """Return 0 when the gate passes, 1 on a violation, 2 on an unusable report."""
    if len(argv) != 1:
        sys.stderr.write("usage: python -m hub_tools.coverage_gate <coverage.json>\n")
        return 2
    try:
        violations = find_violations(load_report(Path(argv[0])))
    except CoverageReportError as error:
        sys.stderr.write(f"coverage gate: {error}\n")
        return 2
    for violation in violations:
        sys.stdout.write(_describe(violation))
    if violations:
        return 1
    sys.stdout.write("coverage gate passed\n")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
