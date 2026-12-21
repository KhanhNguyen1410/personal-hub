"""Upload, list, rename, download and delete documents over HTTP, on a real Postgres and disk."""

import os
import uuid
from collections.abc import AsyncIterator, MutableMapping
from datetime import UTC, datetime

import pytest
from learning_api import LearningApi
from sqlalchemy import text
from starlette.types import Message

pytestmark = pytest.mark.integration

DOCUMENTS = "/v1/documents"
MISSING = "00000000-0000-4000-8000-000000000404"
OCTET = {"Content-Type": "application/octet-stream"}
SMALL_LIMIT = [{"max_upload_bytes": 10}]


async def upload(
    api: LearningApi, content: bytes = b"hello", name: str = "a.txt", **extra: str
) -> dict[str, object]:
    response = await api.client.post(
        DOCUMENTS,
        params={"name": name},
        content=content,
        headers={**api.auth(), **OCTET, **extra},
    )
    assert response.status_code == 201, response.text
    created: dict[str, object] = response.json()
    return created


def stored_files(api: LearningApi) -> list[str]:
    return sorted(path.name for path in api.files_dir.iterdir())


async def test_upload_then_download_returns_identical_bytes(api: LearningApi) -> None:
    payload = os.urandom(300 * 1024)  # more than one 64 KiB block

    created = await upload(api, payload, "random.bin")
    downloaded = await api.client.get(f"{DOCUMENTS}/{created['id']}/content", headers=api.auth())

    assert downloaded.status_code == 200
    assert downloaded.content == payload
    assert created["size_bytes"] == len(payload)
    assert created["name"] == "random.bin"
    assert created["content_type"] == "application/octet-stream"
    assert len(str(created["sha256"])) == 64
    assert stored_files(api) == [uuid.UUID(str(created["id"])).hex]


async def test_download_is_an_attachment_with_the_vietnamese_name(api: LearningApi) -> None:
    created = await upload(api, b"%PDF", "Báo cáo.pdf")

    response = await api.client.get(f"{DOCUMENTS}/{created['id']}/content", headers=api.auth())

    assert response.headers["content-disposition"] == (
        "attachment; filename=\"document\"; filename*=UTF-8''B%C3%A1o%20c%C3%A1o.pdf"
    )
    assert response.headers["content-type"].startswith("application/pdf")
    assert response.headers["content-length"] == "4"


async def test_quotes_and_crlf_in_name_cannot_inject_headers(api: LearningApi) -> None:
    bad = await api.client.post(
        DOCUMENTS,
        params={"name": "a\r\nX-Evil: 1"},
        content=b"x",
        headers={**api.auth(), **OCTET},
    )
    created = await upload(api, b"x", 'we"ird.txt')

    response = await api.client.get(f"{DOCUMENTS}/{created['id']}/content", headers=api.auth())

    assert bad.status_code == 422
    assert stored_files(api) == [uuid.UUID(str(created["id"])).hex]
    assert response.status_code == 200
    assert response.headers["content-disposition"].count("\n") == 0
    assert "x-evil" not in response.headers
    assert response.headers["content-disposition"].endswith("we%22ird.txt")


@pytest.mark.parametrize("settings", SMALL_LIMIT, indirect=True)
async def test_declared_length_over_limit_is_413(api: LearningApi) -> None:
    response = await api.client.post(
        DOCUMENTS,
        params={"name": "big.bin"},
        content=b"x" * 11,
        headers={**api.auth(), **OCTET},
    )

    assert response.status_code == 413
    assert response.json()["type"] == "urn:hub:problem:document-too-large"
    assert stored_files(api) == []


@pytest.mark.parametrize("settings", SMALL_LIMIT, indirect=True)
async def test_declared_length_over_limit_is_refused_without_reading_the_body(
    api: LearningApi,
) -> None:
    read: list[int] = []

    async def body() -> AsyncIterator[bytes]:
        read.append(1)  # runs only if the server asks for the body
        yield b"x" * 11

    response = await api.client.post(
        DOCUMENTS,
        params={"name": "big.bin"},
        content=body(),
        headers={**api.auth(), **OCTET, "Content-Length": "11"},
    )

    assert response.status_code == 413
    assert read == []


@pytest.mark.parametrize("settings", SMALL_LIMIT, indirect=True)
async def test_stream_longer_than_limit_without_content_length_is_413(api: LearningApi) -> None:
    async def body() -> AsyncIterator[bytes]:  # a generator makes httpx send it chunked
        yield b"x" * 6
        yield b"y" * 6

    response = await api.client.post(
        DOCUMENTS, params={"name": "big.bin"}, content=body(), headers={**api.auth(), **OCTET}
    )

    assert response.status_code == 413
    assert "content-length" not in response.request.headers
    assert stored_files(api) == []
    async with api.engine.connect() as conn:
        assert await conn.scalar(text("SELECT count(*) FROM learning.documents")) == 0


async def test_empty_upload_is_422(api: LearningApi) -> None:
    response = await api.client.post(
        DOCUMENTS, params={"name": "empty.txt"}, content=b"", headers={**api.auth(), **OCTET}
    )

    assert response.status_code == 422
    assert response.json()["type"] == "urn:hub:problem:empty-document"
    assert stored_files(api) == []


async def test_upload_without_a_name_is_422(api: LearningApi) -> None:
    response = await api.client.post(DOCUMENTS, content=b"x", headers={**api.auth(), **OCTET})

    assert response.status_code == 422


async def test_html_file_is_still_an_attachment(api: LearningApi) -> None:
    created = await upload(api, b"<script>alert(1)</script>", "page.html")

    response = await api.client.get(f"{DOCUMENTS}/{created['id']}/content", headers=api.auth())

    assert created["content_type"] == "text/html"
    assert response.headers["content-disposition"].startswith("attachment;")
    assert response.content == b"<script>alert(1)</script>"


async def test_declared_content_type_of_the_client_is_ignored(api: LearningApi) -> None:
    created = await upload(api, b"data", "notes.txt", **{"Content-Type": "text/html"})

    assert created["content_type"] == "text/plain"


async def test_rename_changes_only_the_name(api: LearningApi) -> None:
    created = await upload(api, b"data", "old.pdf")

    response = await api.client.put(
        f"{DOCUMENTS}/{created['id']}", json={"name": "Mới.pdf"}, headers=api.auth()
    )

    assert response.status_code == 200
    assert response.json() == {**created, "name": "Mới.pdf"}
    download = await api.client.get(f"{DOCUMENTS}/{created['id']}/content", headers=api.auth())
    assert download.content == b"data"


@pytest.mark.parametrize("name", ["", "..", "a\u0000b", "x" * 256])
async def test_rename_to_a_bad_name_is_422(api: LearningApi, name: str) -> None:
    created = await upload(api)

    response = await api.client.put(
        f"{DOCUMENTS}/{created['id']}", json={"name": name}, headers=api.auth()
    )

    assert response.status_code == 422


async def test_delete_removes_row_and_file(api: LearningApi) -> None:
    created = await upload(api)

    deleted = await api.client.delete(f"{DOCUMENTS}/{created['id']}", headers=api.auth())

    assert deleted.status_code == 204
    assert stored_files(api) == []
    gone = await api.client.get(f"{DOCUMENTS}/{created['id']}/content", headers=api.auth())
    assert gone.status_code == 404


async def test_missing_file_on_disk_is_500_stored_file_missing(api: LearningApi) -> None:
    created = await upload(api)
    for path in api.files_dir.iterdir():
        path.unlink()

    response = await api.client.get(f"{DOCUMENTS}/{created['id']}/content", headers=api.auth())

    assert response.status_code == 500
    assert response.json()["type"] == "urn:hub:problem:stored-file-missing"
    assert str(api.files_dir) not in response.text


@pytest.mark.parametrize("method", ["content", "put", "delete"])
async def test_unknown_document_is_404(api: LearningApi, method: str) -> None:
    url = f"{DOCUMENTS}/{MISSING}"
    calls = {
        "content": lambda: api.client.get(f"{url}/content", headers=api.auth()),
        "put": lambda: api.client.put(url, json={"name": "x"}, headers=api.auth()),
        "delete": lambda: api.client.delete(url, headers=api.auth()),
    }

    response = await calls[method]()

    assert response.status_code == 404
    assert response.json()["type"] == "urn:hub:problem:not-found"


async def test_read_scope_cannot_upload_rename_or_delete(api: LearningApi) -> None:
    created = await upload(api)
    read = api.auth("learning:read")
    url = f"{DOCUMENTS}/{created['id']}"

    statuses = [
        (
            await api.client.post(
                DOCUMENTS, params={"name": "x"}, content=b"x", headers={**read, **OCTET}
            )
        ).status_code,
        (await api.client.put(url, json={"name": "x"}, headers=read)).status_code,
        (await api.client.delete(url, headers=read)).status_code,
    ]

    assert statuses == [403, 403, 403]
    assert (await api.client.get(f"{url}/content", headers=read)).status_code == 200
    assert stored_files(api) == [uuid.UUID(str(created["id"])).hex]


async def test_list_is_newest_first_and_pages(api: LearningApi) -> None:
    created = [await upload(api, b"x", f"file{number}.txt") for number in range(5)]
    newest_first = [str(item["id"]) for item in reversed(created)]

    seen: list[str] = []
    cursor: str | None = None
    pages = 0
    while True:
        params: dict[str, str | int] = {"limit": 2}
        if cursor:
            params["cursor"] = cursor
        response = await api.client.get(DOCUMENTS, params=params, headers=api.auth())
        assert response.status_code == 200
        page = response.json()
        seen.extend(item["id"] for item in page["items"])
        pages += 1
        cursor = page["next_cursor"]
        if cursor is None:
            break

    assert pages == 3
    assert seen == newest_first


async def test_documents_created_at_the_same_instant_page_without_gaps(api: LearningApi) -> None:
    instant = datetime(2026, 12, 19, 9, 0, tzinfo=UTC)
    async with api.engine.begin() as conn:
        for number in range(5):
            await conn.execute(
                text(
                    "INSERT INTO learning.documents "
                    "(id, name, content_type, size_bytes, sha256, created_at) "
                    "VALUES (:id, :name, 'text/plain', 1, :sha, :at)"
                ),
                {"id": uuid.uuid4(), "name": f"d{number}", "sha": "0" * 64, "at": instant},
            )
    full = await api.client.get(DOCUMENTS, params={"limit": 100}, headers=api.auth())
    everything = [item["id"] for item in full.json()["items"]]

    first = (await api.client.get(DOCUMENTS, params={"limit": 3}, headers=api.auth())).json()
    second = (
        await api.client.get(
            DOCUMENTS, params={"limit": 3, "cursor": first["next_cursor"]}, headers=api.auth()
        )
    ).json()

    assert [item["id"] for item in first["items"] + second["items"]] == everything
    assert second["next_cursor"] is None


async def test_list_has_no_file_content_or_storage_key(api: LearningApi) -> None:
    await upload(api)

    page = (await api.client.get(DOCUMENTS, headers=api.auth())).json()

    assert set(page["items"][0]) == {
        "id",
        "name",
        "content_type",
        "size_bytes",
        "sha256",
        "created_at",
    }


async def test_client_that_hangs_up_mid_upload_is_400_and_leaves_nothing(api: LearningApi) -> None:
    # httpx cannot hang up halfway, so speak ASGI directly: one block of body, then a disconnect.
    inbox: list[Message] = [
        {"type": "http.request", "body": b"x" * 4096, "more_body": True},
        {"type": "http.disconnect"},
    ]
    sent: list[Message] = []

    async def receive() -> Message:
        return inbox.pop(0)

    async def send(message: Message) -> None:
        sent.append(message)

    scope: MutableMapping[str, object] = {
        "type": "http",
        "asgi": {"version": "3.0"},
        "http_version": "1.1",
        "method": "POST",
        "scheme": "http",
        "path": DOCUMENTS,
        "raw_path": DOCUMENTS.encode(),
        "root_path": "",
        "query_string": b"name=cut.bin",
        "headers": [(k.lower().encode(), v.encode()) for k, v in {**api.auth(), **OCTET}.items()],
        "client": ("127.0.0.1", 1),
        "server": ("test", 80),
    }

    await api.app(dict(scope), receive, send)

    start = next(message for message in sent if message["type"] == "http.response.start")
    assert start["status"] == 400
    assert stored_files(api) == []
    async with api.engine.connect() as conn:
        assert await conn.scalar(text("SELECT count(*) FROM learning.documents")) == 0


async def test_write_scope_cannot_list_or_download(api: LearningApi) -> None:
    created = await upload(api)
    write = api.auth("learning:write")
    url = f"{DOCUMENTS}/{created['id']}"

    statuses = [
        (await api.client.get(DOCUMENTS, headers=write)).status_code,
        (await api.client.get(f"{url}/content", headers=write)).status_code,
    ]

    assert statuses == [403, 403]


async def test_rename_recomputes_the_content_type(api: LearningApi) -> None:
    created = await upload(api, name="report")
    assert created["content_type"] == "application/octet-stream"

    renamed = await api.client.put(
        f"{DOCUMENTS}/{created['id']}", json={"name": "report.pdf"}, headers=api.auth()
    )

    assert renamed.json()["content_type"] == "application/pdf"
    download = await api.client.get(f"{DOCUMENTS}/{created['id']}/content", headers=api.auth())
    assert download.headers["content-type"].startswith("application/pdf")


async def test_download_is_sandboxed(api: LearningApi) -> None:
    created = await upload(api, name="page.html")

    download = await api.client.get(f"{DOCUMENTS}/{created['id']}/content", headers=api.auth())

    assert download.headers["content-security-policy"] == "sandbox"
