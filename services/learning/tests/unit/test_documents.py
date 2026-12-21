"""The document use cases and the small pure functions around them."""

import asyncio
import hashlib

import pytest
from learning_fakes import (
    NOW,
    FailingStorageDelete,
    FakeDocuments,
    FakeStorage,
    clock,
    stream,
)
from structlog.testing import capture_logs

from learning.adapters.http.documents import content_disposition
from learning.application.documents import DeleteDocument, RenameDocument, UploadDocument
from learning.domain.documents import Document, clean_file_name, content_type_for
from learning.domain.errors import DocumentTooLarge, EmptyDocument, InvalidText

MAX_BYTES = 100


@pytest.mark.parametrize(
    ("raw", "clean"),
    [
        ("../../etc/passwd", "passwd"),
        ("C:\\tmp\\a.pdf", "a.pdf"),
        ("Báo cáo.pdf", "Báo cáo.pdf"),
        ("  spaced.txt ", "spaced.txt"),
        ("mixed/dir\\b.md", "b.md"),
    ],
)
def test_file_name_keeps_only_the_last_part(raw: str, clean: str) -> None:
    assert clean_file_name(raw) == clean


BAD_NAMES = ["", "   ", ".", "..", "a/", "dir\\", "a\r\nb", "a\x00b", "x" * 256]


@pytest.mark.parametrize("raw", BAD_NAMES)
def test_bad_file_names_are_rejected(raw: str) -> None:
    with pytest.raises(InvalidText):
        clean_file_name(raw)


@pytest.mark.parametrize(
    ("name", "expected"),
    [
        ("a.pdf", "application/pdf"),
        ("page.html", "text/html"),
        ("no-extension", "application/octet-stream"),
        ("thing.zzzunknown", "application/octet-stream"),
    ],
)
def test_content_type_comes_from_the_extension_only(name: str, expected: str) -> None:
    assert content_type_for(name) == expected


def upload_case(
    *, max_bytes: int = MAX_BYTES, documents: FakeDocuments | None = None
) -> tuple[UploadDocument, FakeDocuments, FakeStorage]:
    documents = documents or FakeDocuments()
    storage = FakeStorage()
    return (
        UploadDocument(documents=documents, storage=storage, clock=clock, max_bytes=max_bytes),
        documents,
        storage,
    )


async def test_upload_stores_the_bytes_under_the_id_not_the_file_name() -> None:
    upload, documents, storage = upload_case()

    saved = await upload("../../evil.pdf", stream(b"hello ", b"world"))

    assert saved.name == "evil.pdf"
    assert saved.content_type == "application/pdf"
    assert saved.size_bytes == 11
    assert saved.sha256 == hashlib.sha256(b"hello world").hexdigest()
    assert saved.created_at == NOW
    assert list(storage.files) == [saved.id.hex]
    assert documents.rows == {saved.id: saved}


async def test_upload_ignores_a_misleading_extension_for_the_storage_key() -> None:
    upload, _, storage = upload_case()

    saved = await upload("a.html", stream(b"<script>"))

    assert saved.content_type == "text/html"
    assert all(key == saved.id.hex for key in storage.files)


async def test_database_failure_removes_the_stored_file() -> None:
    upload, documents, storage = upload_case(documents=FakeDocuments(fail_add=True))

    with pytest.raises(RuntimeError, match="database is down"):
        await upload("a.txt", stream(b"data"))

    assert storage.files == {}
    assert documents.rows == {}


async def test_failure_after_the_row_was_saved_keeps_the_file() -> None:
    # The connection dropped during COMMIT: the database may well have committed.
    upload, documents, storage = upload_case(documents=FakeDocuments(commit_then_fail=True))

    with pytest.raises(ConnectionResetError):
        await upload("a.txt", stream(b"data"))

    assert len(documents.rows) == 1
    assert list(storage.files) == [next(iter(documents.rows)).hex]


async def test_unknown_outcome_keeps_the_file_and_logs_it() -> None:
    documents = FakeDocuments(fail_add=True, fail_get=True)
    upload, _, storage = upload_case(documents=documents)

    with capture_logs() as logs, pytest.raises(RuntimeError, match="database is down"):
        await upload("a.txt", stream(b"data"))

    assert len(storage.files) == 1  # an orphan file is safer than a row without a file
    assert [entry["event"] for entry in logs] == ["document_file_kept"]


async def test_cancelled_upload_removes_the_file_when_nothing_was_saved() -> None:
    started = asyncio.Event()
    upload, documents, storage = upload_case(documents=FakeDocuments(hang_add=started))

    task = asyncio.create_task(upload("a.txt", stream(b"data")))
    await started.wait()
    task.cancel()
    with pytest.raises(asyncio.CancelledError):
        await task

    assert storage.files == {}
    assert documents.rows == {}


async def test_empty_upload_is_refused_and_leaves_nothing() -> None:
    upload, documents, storage = upload_case()

    with pytest.raises(EmptyDocument):
        await upload("a.txt", stream())

    assert storage.files == {}
    assert documents.rows == {}


async def test_too_large_upload_is_refused_and_leaves_nothing() -> None:
    upload, documents, storage = upload_case(max_bytes=5)

    with pytest.raises(DocumentTooLarge):
        await upload("a.txt", stream(b"123", b"456"))

    assert storage.files == {}
    assert documents.rows == {}


async def test_upload_with_a_bad_name_reads_no_bytes() -> None:
    upload, _, storage = upload_case()

    with pytest.raises(InvalidText):
        await upload("..", stream(b"data"))

    assert storage.files == {}


async def test_delete_removes_the_row_then_the_file() -> None:
    upload, documents, storage = upload_case()
    saved = await upload("a.txt", stream(b"data"))

    await DeleteDocument(documents=documents, storage=storage)(saved.id)

    assert documents.rows == {}
    assert storage.files == {}


@pytest.mark.parametrize("error", [OSError("disk on fire"), RuntimeError("backend exploded")])
async def test_storage_failure_on_delete_is_logged_not_raised(error: Exception) -> None:
    documents = FakeDocuments()
    storage = FailingStorageDelete(error)
    saved = await UploadDocument(
        documents=documents, storage=storage, clock=clock, max_bytes=MAX_BYTES
    )("a.txt", stream(b"data"))

    with capture_logs() as logs:
        await DeleteDocument(documents=documents, storage=storage)(saved.id)

    assert documents.rows == {}  # the row is gone: the worst case is an orphan file
    assert [entry["event"] for entry in logs] == ["document_file_orphaned"]
    assert logs[0]["document_id"] == str(saved.id)


async def test_rename_cleans_the_name_and_keeps_everything_else() -> None:
    upload, documents, _ = upload_case()
    saved = await upload("old.pdf", stream(b"data"))

    renamed = await RenameDocument(documents=documents)(saved.id, "  C:\\x\\Báo cáo.pdf ")

    assert renamed == Document(
        id=saved.id,
        name="Báo cáo.pdf",
        content_type=saved.content_type,
        size_bytes=saved.size_bytes,
        sha256=saved.sha256,
        created_at=saved.created_at,
    )


async def test_rename_to_a_bad_name_changes_nothing() -> None:
    upload, documents, _ = upload_case()
    saved = await upload("old.pdf", stream(b"data"))

    with pytest.raises(InvalidText):
        await RenameDocument(documents=documents)(saved.id, "..")

    assert documents.rows[saved.id].name == "old.pdf"


def test_content_disposition_hides_the_real_name_in_the_ascii_part() -> None:
    header = content_disposition("Báo cáo.pdf")

    assert header == "attachment; filename=\"document\"; filename*=UTF-8''B%C3%A1o%20c%C3%A1o.pdf"


@pytest.mark.parametrize("name", ['a"b.txt', "a'b*c.txt", "a;b\\c.txt", "a\r\nX-Evil: 1"])
def test_content_disposition_is_always_one_safe_line(name: str) -> None:
    header = content_disposition(name)

    assert "\r" not in header
    assert "\n" not in header
    assert header.startswith("attachment; filename=\"document\"; filename*=UTF-8''")
    value = header.split("''", 1)[1]
    assert all(char.isalnum() or char in "%._-~" for char in value)
