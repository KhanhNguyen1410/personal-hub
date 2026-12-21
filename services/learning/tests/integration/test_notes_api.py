"""CRUD on notes over HTTP, against a real Postgres."""

import uuid
from datetime import UTC, datetime

import pytest
from learning_api import LearningApi
from sqlalchemy import text

pytestmark = pytest.mark.integration

NOTES = "/v1/notes"
MISSING = "00000000-0000-4000-8000-000000000404"
BODY_LIMIT = 200_000
MARKDOWN = (
    "# Tiêu đề 🚀\n\n```python\nprint('xin chào')  \n\tindented\n```\n\nCafe\u0301 — “quoted”"
)


async def create(api: LearningApi, title: str = "Ghi chú", body: str = "") -> dict[str, object]:
    response = await api.client.post(NOTES, json={"title": title, "body": body}, headers=api.auth())
    assert response.status_code == 201, response.text
    created: dict[str, object] = response.json()
    return created


async def recent(api: LearningApi, **query: str | int) -> dict[str, object]:
    response = await api.client.get(NOTES, params=query, headers=api.auth())
    assert response.status_code == 200, response.text
    page: dict[str, object] = response.json()
    return page


async def test_create_get_update_delete_round_trip(api: LearningApi) -> None:
    created = await create(api, "Học Postgres", MARKDOWN)
    url = f"{NOTES}/{created['id']}"

    fetched = await api.client.get(url, headers=api.auth())
    updated = await api.client.put(
        url, json={"title": "Đổi", "body": MARKDOWN + "\nthêm", "version": 1}, headers=api.auth()
    )
    deleted = await api.client.delete(url, headers=api.auth())

    assert fetched.json() == created
    assert created["version"] == 1
    assert updated.status_code == 200
    assert updated.json()["version"] == 2
    assert updated.json()["body"] == MARKDOWN + "\nthêm"
    assert deleted.status_code == 204
    assert (await api.client.get(url, headers=api.auth())).status_code == 404


async def test_body_keeps_every_character(api: LearningApi) -> None:
    created = await create(api, "t", MARKDOWN)

    assert created["body"] == MARKDOWN


async def test_list_is_newest_edit_first_and_has_no_body(api: LearningApi) -> None:
    first = await create(api, "first", "body one")
    second = await create(api, "second", "body two")
    await api.client.put(
        f"{NOTES}/{first['id']}",
        json={"title": "first", "body": "edited", "version": 1},
        headers=api.auth(),
    )

    page = await recent(api)

    items: list[dict[str, object]] = page["items"]  # type: ignore[assignment]
    assert [item["id"] for item in items] == [first["id"], second["id"]]
    assert all("body" not in item for item in items)
    assert items[0]["title"] == "first"
    assert page["next_cursor"] is None


async def test_notes_edited_at_the_same_instant_page_without_gaps(api: LearningApi) -> None:
    instant = datetime(2026, 12, 19, 9, 0, tzinfo=UTC)
    ids = [uuid.uuid4() for _ in range(5)]
    async with api.engine.begin() as conn:
        for number, note_id in enumerate(ids):
            await conn.execute(
                text(
                    "INSERT INTO learning.notes (id, title, body, created_at, updated_at) "
                    "VALUES (:id, :title, '', :at, :at)"
                ),
                {"id": note_id, "title": f"n{number}", "at": instant},
            )
    listing = await recent(api, limit=100)
    everything = [n["id"] for n in listing["items"]]  # type: ignore[attr-defined]

    seen: list[object] = []
    cursor: str | None = None
    pages = 0
    while True:
        page = await recent(api, limit=2, **({"cursor": cursor} if cursor else {}))
        seen.extend(n["id"] for n in page["items"])  # type: ignore[attr-defined]
        pages += 1
        cursor = page["next_cursor"]  # type: ignore[assignment]
        if cursor is None:
            break

    assert pages == 3
    assert seen == everything
    assert len(set(seen)) == 5


async def test_stale_version_is_409_and_keeps_the_other_tabs_text(api: LearningApi) -> None:
    created = await create(api, "original", "start")
    url = f"{NOTES}/{created['id']}"
    await api.client.put(
        url, json={"title": "tab A", "body": "from A", "version": 1}, headers=api.auth()
    )

    stale = await api.client.put(
        url, json={"title": "tab B", "body": "from B", "version": 1}, headers=api.auth()
    )

    assert stale.status_code == 409
    assert stale.json()["type"] == "urn:hub:problem:version-conflict"
    current = (await api.client.get(url, headers=api.auth())).json()
    assert (current["title"], current["body"]) == ("tab A", "from A")


async def test_body_over_200000_characters_is_422(api: LearningApi) -> None:
    response = await api.client.post(
        NOTES, json={"title": "big", "body": "x" * (BODY_LIMIT + 1)}, headers=api.auth()
    )

    assert response.status_code == 422
    assert response.json()["type"] == "urn:hub:problem:invalid-text"


async def test_body_of_exactly_200000_characters_is_stored(api: LearningApi) -> None:
    created = await create(api, "big", "x" * BODY_LIMIT)

    assert len(str(created["body"])) == BODY_LIMIT


async def test_body_with_nul_is_422_not_500(api: LearningApi) -> None:
    created = await create(api)

    on_create = await api.client.post(
        NOTES, json={"title": "ok", "body": "a\u0000b"}, headers=api.auth()
    )
    on_update = await api.client.put(
        f"{NOTES}/{created['id']}",
        json={"title": "ok", "body": "a\u0000b", "version": 1},
        headers=api.auth(),
    )

    assert on_create.status_code == on_update.status_code == 422


@pytest.mark.parametrize("title", ["", "   ", "x" * 201])
async def test_bad_titles_are_422(api: LearningApi, title: str) -> None:
    response = await api.client.post(NOTES, json={"title": title, "body": ""}, headers=api.auth())

    assert response.status_code == 422


@pytest.mark.parametrize("method", ["get", "put", "delete"])
async def test_unknown_note_is_404(api: LearningApi, method: str) -> None:
    url = f"{NOTES}/{MISSING}"
    calls = {
        "get": lambda: api.client.get(url, headers=api.auth()),
        "put": lambda: api.client.put(
            url, json={"title": "x", "body": "", "version": 1}, headers=api.auth()
        ),
        "delete": lambda: api.client.delete(url, headers=api.auth()),
    }

    response = await calls[method]()

    assert response.status_code == 404
    assert response.json()["type"] == "urn:hub:problem:not-found"


async def test_script_in_body_is_stored_verbatim(api: LearningApi) -> None:
    # The backend does not filter HTML; the frontend must render it safely.
    body = "<script>alert(1)</script> <img src=x onerror=alert(2)>"
    created = await create(api, "<b>x</b>", body)

    fetched = (await api.client.get(f"{NOTES}/{created['id']}", headers=api.auth())).json()

    assert (fetched["title"], fetched["body"]) == ("<b>x</b>", body)


async def test_read_scope_cannot_write(api: LearningApi) -> None:
    created = await create(api)
    read = api.auth("learning:read")
    url = f"{NOTES}/{created['id']}"

    statuses = [
        (await api.client.post(NOTES, json={"title": "x", "body": ""}, headers=read)).status_code,
        (
            await api.client.put(url, json={"title": "x", "body": "", "version": 1}, headers=read)
        ).status_code,
        (await api.client.delete(url, headers=read)).status_code,
    ]

    assert statuses == [403, 403, 403]
    assert (await api.client.get(url, headers=read)).status_code == 200


async def test_limit_out_of_range_is_422(api: LearningApi) -> None:
    for limit in (0, 101):
        response = await api.client.get(NOTES, params={"limit": limit}, headers=api.auth())
        assert response.status_code == 422


async def test_bad_cursor_is_400(api: LearningApi) -> None:
    response = await api.client.get(NOTES, params={"cursor": "!!!"}, headers=api.auth())

    assert response.status_code == 400
    assert response.json()["type"] == "urn:hub:problem:invalid-cursor"


async def test_write_scope_cannot_read(api: LearningApi) -> None:
    created = await create(api)
    write = api.auth("learning:write")

    statuses = [
        (await api.client.get(NOTES, headers=write)).status_code,
        (await api.client.get(f"{NOTES}/{created['id']}", headers=write)).status_code,
    ]

    assert statuses == [403, 403]


async def test_oversized_json_body_is_refused_before_it_is_read(api: LearningApi) -> None:
    huge = {"Content-Length": str(10 * BODY_LIMIT), "Content-Type": "application/json"}

    response = await api.client.post(NOTES, content=b"{}", headers={**api.auth(), **huge})

    assert response.status_code == 413
    assert response.json()["type"] == "urn:hub:problem:body-too-large"
