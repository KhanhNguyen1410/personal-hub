"""What makes a restore drill red, and what a real restore asks first."""

import hashlib
import io
import tarfile
from collections.abc import Callable, Mapping
from pathlib import Path

import pytest

from hub_tools import restore
from hub_tools.environment import Environment, RestoreError, StoredDocument
from hub_tools.restore_drill import Outcome, compare_documents, compare_rows, newest_backup

KEY = "0" * 31 + "a"


def documents_tar(files: Mapping[str, bytes]) -> io.BytesIO:
    buffer = io.BytesIO()
    with tarfile.open(fileobj=buffer, mode="w") as tar:
        for name, data in files.items():
            info = tarfile.TarInfo(f"./{name}")
            info.size = len(data)
            tar.addfile(info, io.BytesIO(data))
    buffer.seek(0)
    return buffer


def stored(data: bytes) -> StoredDocument:
    return StoredDocument(size=len(data), sha256=hashlib.sha256(data).hexdigest())


def test_equal_rows_and_documents_are_fine() -> None:
    rows = {"hub": {"learning.cards": 3}}

    assert compare_rows(rows, rows) == []
    assert compare_documents({KEY: stored(b"abc")}, documents_tar({KEY: b"abc"})) == []


def test_a_lost_row_or_table_is_reported() -> None:
    expected = {"hub": {"learning.cards": 3, "core.users": 1}}

    problems = compare_rows(expected, {"hub": {"learning.cards": 2}})

    assert problems == [
        "hub: core.users has no rows, the backup counted 1",
        "hub: learning.cards has 2 rows, the backup counted 3",
    ]


def test_a_backup_without_any_table_is_reported() -> None:
    assert compare_rows({"hub": {}}, {"hub": {}}) == ["hub: the backup holds no table at all"]


def test_a_missing_document_is_reported() -> None:
    problems = compare_documents({KEY: stored(b"abc")}, documents_tar({}))

    assert problems == [f"document {KEY}: the file is missing"]


def test_a_changed_document_is_reported() -> None:
    problems = compare_documents({KEY: stored(b"abc")}, documents_tar({KEY: b"abd"}))

    assert problems == [f"document {KEY}: the file is not the one that was uploaded"]


def test_a_file_without_a_row_is_no_problem() -> None:
    assert compare_documents({}, documents_tar({KEY: b"abc"})) == []


def test_the_newest_backup_is_the_default(tmp_path: Path) -> None:
    for name in ("hub-20261223T021500Z-deploy.tar", "hub-20261224T021500Z-daily.tar", "z.tar"):
        (tmp_path / name).touch()

    assert newest_backup(tmp_path).name == "hub-20261224T021500Z-daily.tar"


def test_an_empty_backup_directory_is_an_error(tmp_path: Path) -> None:
    with pytest.raises(RestoreError, match="make backup-pull"):
        newest_backup(tmp_path)


# --- the real restore ------------------------------------------------------------------------


@pytest.mark.parametrize("typed", ["", "y", "yes", "Staging", "personal-hub-staging"])
def test_restore_needs_the_environment_name_typed(
    typed: str, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    touched: list[str] = []
    monkeypatch.setattr("builtins.input", lambda _prompt: typed)
    monkeypatch.setattr(restore, "require_maintenance", lambda *_a: None)
    monkeypatch.setattr(Environment, "require_ready", lambda _self: None)
    monkeypatch.setattr(restore, "drill", lambda *_a, **_k: touched.append("drill"))
    monkeypatch.setattr(restore, "overwrite", lambda *_a, **_k: touched.append("overwrite"))

    code = restore.main(["--env", "staging", "--backup", str(tmp_path / "b.tar")])

    assert code == 1
    assert touched == []


def test_restore_without_a_terminal_changes_nothing(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    def closed(_prompt: str) -> str:
        raise EOFError

    monkeypatch.setattr("builtins.input", closed)
    monkeypatch.setattr(restore, "require_maintenance", lambda *_a: None)
    monkeypatch.setattr(Environment, "require_ready", lambda _self: None)
    monkeypatch.setattr(restore, "overwrite", lambda *_a, **_k: pytest.fail("overwrote"))

    assert restore.main(["--env", "staging", "--backup", str(tmp_path / "b.tar")]) == 1


SERVER = "ssh://ops@hub-staging"


@pytest.fixture
def steps(monkeypatch: pytest.MonkeyPatch) -> list[str]:
    """Everything `restore` does, in order, up to the drill and the overwriting."""
    seen: list[str] = []

    def step(name: str, result: object) -> Callable[..., object]:
        def record(*_args: object, **_options: object) -> object:
            seen.append(name)
            return result

        return record

    monkeypatch.setattr("builtins.input", step("confirm", "staging"))
    monkeypatch.setattr(Environment, "require_ready", lambda _self: None)
    monkeypatch.setattr(restore, "drill", step("drill", Outcome(problems=())))
    monkeypatch.setattr(restore, "overwrite", step("overwrite", []))
    return seen


def answer_status(monkeypatch: pytest.MonkeyPatch, steps: list[str], *answers: str) -> None:
    """What `hub_deploy.py status` prints, one answer per question; the last one stays."""
    left = list(answers)

    def run_step(args: list[str]) -> str:
        steps.append(" ".join(args[-9:]))
        return left.pop(0) if len(left) > 1 else left[0]

    monkeypatch.setattr(restore, "run_step", run_step)


def restore_staging(tmp_path: Path, *, host: str = SERVER) -> int:
    return restore.main(["--env", "staging", "--backup", str(tmp_path / "b.tar"), "--host", host])


def test_staging_is_restored_only_in_maintenance(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, steps: list[str]
) -> None:
    answer_status(monkeypatch, steps, "maintenance: on\ncurrent:  a\n")

    assert restore_staging(tmp_path) == 0

    asked = (
        "ssh://ops@hub-staging sudo -n /usr/bin/python3 /usr/local/lib/hub/hub_deploy.py "
        "--config /etc/hub/deploy.toml status"
    )
    assert [step.endswith(asked) or step for step in steps] == [
        *(True, "confirm", "drill", True, "overwrite")
    ]


@pytest.mark.parametrize(
    "answer",
    [
        *("maintenance: off\n", "maintenance: unknown, cannot tell\n", ""),
        "current:  a\nupdates:  paused\n",  # a script from before there was a maintenance
    ],
)
def test_without_proof_of_maintenance_staging_is_left_alone(  # noqa: PLR0913, PLR0917
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    steps: list[str],
    capsys: pytest.CaptureFixture[str],
    answer: str,
) -> None:
    answer_status(monkeypatch, steps, answer)

    assert restore_staging(tmp_path) == 1

    assert "make staging-maintenance" in capsys.readouterr().err
    assert len(steps) == 1


def test_a_maintenance_that_ended_during_the_drill_stops_the_restore(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, steps: list[str]
) -> None:
    answer_status(monkeypatch, steps, "maintenance: on\n", "maintenance: off\n")

    assert restore_staging(tmp_path) == 1

    assert "overwrite" not in steps


@pytest.mark.parametrize("host", ["", "tcp://hub-staging:2375", "ssh://-oProxyCommand=x", "a b"])
def test_a_staging_that_cannot_be_asked_is_left_alone(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, steps: list[str], host: str
) -> None:
    answer_status(monkeypatch, steps, "maintenance: on\n")

    assert restore.main(["--env", "staging", "--backup", str(tmp_path / "b.tar"), f"--host={host}"])

    assert steps == []


def test_the_dev_environment_has_no_maintenance(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, steps: list[str]
) -> None:
    monkeypatch.setattr("builtins.input", lambda _prompt: "dev")
    answer_status(monkeypatch, steps, "")

    assert restore.main(["--env", "dev", "--backup", str(tmp_path / "b.tar")]) == 0

    assert steps == ["drill", "overwrite"]


def test_a_running_service_blocks_the_restore(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(Environment, "running_services", lambda _self: {"postgres", "learning"})

    with pytest.raises(RestoreError, match="stop these first: learning"):
        Environment(docker=("docker",), project="hub-test").require_ready()


def test_a_stopped_postgres_blocks_the_restore(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(Environment, "running_services", lambda _self: set())

    with pytest.raises(RestoreError, match="postgres is not running"):
        Environment(docker=("docker",), project="hub-test").require_ready()
