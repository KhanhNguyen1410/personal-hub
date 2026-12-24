"""What makes a restore drill red, and what a real restore asks first."""

import hashlib
import io
import tarfile
from collections.abc import Mapping
from pathlib import Path

import pytest

from hub_tools import restore
from hub_tools.environment import Environment, RestoreError, StoredDocument
from hub_tools.restore_drill import compare_documents, compare_rows, newest_backup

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
    monkeypatch.setattr(Environment, "require_ready", lambda _self: None)
    monkeypatch.setattr(restore, "overwrite", lambda *_a, **_k: pytest.fail("overwrote"))

    assert restore.main(["--env", "staging", "--backup", str(tmp_path / "b.tar")]) == 1


def test_a_running_service_blocks_the_restore(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(Environment, "running_services", lambda _self: {"postgres", "learning"})

    with pytest.raises(RestoreError, match="stop these first: learning"):
        Environment(docker=("docker",), project="hub-test").require_ready()


def test_a_stopped_postgres_blocks_the_restore(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(Environment, "running_services", lambda _self: set())

    with pytest.raises(RestoreError, match="postgres is not running"):
        Environment(docker=("docker",), project="hub-test").require_ready()
