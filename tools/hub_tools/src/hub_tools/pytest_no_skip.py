"""Pytest plugin: a skipped test fails the session.

CLAUDE.md: integration tests must fail without Docker, never skip.
"""

import pytest

_skipped: list[str] = []


def pytest_runtest_logreport(report: pytest.TestReport) -> None:
    # WATCH: xfail cũng có outcome "skipped"; `wasxfail` phân biệt nó với skip thật.
    if report.skipped and not hasattr(report, "wasxfail"):
        _skipped.append(report.nodeid)


def pytest_sessionstart() -> None:
    _skipped.clear()


@pytest.hookimpl(trylast=True)
def pytest_sessionfinish(session: pytest.Session) -> None:
    # LEARN: đổi `session.exitstatus` ở hook này đổi được exit code cuối cùng của pytest.
    if _skipped:
        session.exitstatus = pytest.ExitCode.TESTS_FAILED


def pytest_terminal_summary(terminalreporter: pytest.TerminalReporter) -> None:
    for nodeid in _skipped:
        terminalreporter.write_line(f"skipped tests are not allowed: {nodeid}", red=True)
