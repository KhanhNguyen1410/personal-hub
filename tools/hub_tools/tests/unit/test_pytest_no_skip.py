"""The plugin turns a skipped test into a failed session (CLAUDE.md: no skip without Docker)."""

import pytest

pytest_plugins = ["pytester"]

SKIPPING_TEST = """
import pytest

def test_skipped():
    pytest.skip("no docker")
"""
PASSING_TEST = "def test_passes():\n    assert True\n"


def test_session_fails_when_a_test_is_skipped(pytester: pytest.Pytester) -> None:
    pytester.makepyfile(SKIPPING_TEST)

    result = pytester.runpytest_subprocess("-p", "hub_tools.pytest_no_skip")

    assert result.ret == 1
    result.stdout.fnmatch_lines(["*skipped tests are not allowed: *test_skipped*"])


def test_session_passes_when_nothing_is_skipped(pytester: pytest.Pytester) -> None:
    pytester.makepyfile(PASSING_TEST)

    result = pytester.runpytest_subprocess("-p", "hub_tools.pytest_no_skip")

    assert result.ret == 0
