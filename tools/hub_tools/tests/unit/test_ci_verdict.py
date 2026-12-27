import json

import pytest

from hub_tools.ci_verdict import main, problems

PASSED = {"result": "success", "outputs": {}}


def needs(*, paper: str, wanted: str) -> dict[str, dict[str, object]]:
    return {
        "changes": {"result": "success", "outputs": {"paper": wanted}},
        "tests": dict(PASSED),
        "paper": {"result": paper, "outputs": {}},
    }


def test_everything_green_passes() -> None:
    assert problems(needs(paper="success", wanted="true")) == []


def test_paper_may_be_skipped_when_nothing_it_covers_changed() -> None:
    assert problems(needs(paper="skipped", wanted="false")) == []


def test_paper_may_not_be_skipped_when_it_was_wanted() -> None:
    assert problems(needs(paper="skipped", wanted="true")) == ["paper: skipped"]


@pytest.mark.parametrize("result", ["failure", "cancelled", "skipped"])
def test_any_other_job_must_have_succeeded(result: str) -> None:
    jobs = needs(paper="skipped", wanted="false")
    jobs["tests"]["result"] = result

    assert problems(jobs) == [f"tests: {result}"]


def test_a_failed_detection_does_not_excuse_paper() -> None:
    jobs = needs(paper="skipped", wanted="false")
    jobs["changes"] = {"result": "failure", "outputs": {}}

    assert problems(jobs) == ["changes: failure", "paper: skipped"]


def test_no_jobs_at_all_is_a_problem() -> None:
    assert problems({}) != []


def test_exit_code_and_message(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    monkeypatch.setenv("NEEDS", json.dumps(needs(paper="failure", wanted="true")))

    assert main() == 1
    assert "paper: failure" in capsys.readouterr().err
