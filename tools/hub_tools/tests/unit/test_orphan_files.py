"""Orphan files: listed by default, deleted only on request."""

import pytest

from hub_tools import orphan_files
from hub_tools.environment import Environment, Server, StoredDocument
from hub_tools.orphan_files import find_orphans

KNOWN, ORPHAN = "0" * 32, "f" * 32


@pytest.fixture
def deleted(monkeypatch: pytest.MonkeyPatch) -> list[str]:
    names: list[str] = []
    monkeypatch.setattr(Environment, "files", lambda _self: [KNOWN, ORPHAN, "notes.txt"])
    monkeypatch.setattr(
        Server, "documents", lambda _self: {KNOWN: StoredDocument(size=1, sha256="x")}
    )
    monkeypatch.setattr(Environment, "delete_files", lambda _self, found: names.extend(found))
    return names


def test_a_file_without_a_row_is_an_orphan() -> None:
    assert find_orphans([ORPHAN, KNOWN], {KNOWN}) == [ORPHAN]


def test_a_file_that_is_not_a_document_is_never_an_orphan() -> None:
    assert find_orphans(["notes.txt", f".{ORPHAN}.part", "-rf"], set()) == []


def test_orphan_files_are_only_listed_by_default(
    deleted: list[str], capsys: pytest.CaptureFixture[str]
) -> None:
    code = orphan_files.main(["--env", "test"])

    assert code == 0
    output = capsys.readouterr().out
    assert ORPHAN in output
    # Without this, a document of a minute ago looks lost: "0 of 0 files".
    assert "less than 60 minutes old are not counted" in output
    assert deleted == []


def test_the_flag_deletes_only_the_orphans(deleted: list[str]) -> None:
    assert orphan_files.main(["--env", "test", "--delete"]) == 0

    assert deleted == [ORPHAN]
