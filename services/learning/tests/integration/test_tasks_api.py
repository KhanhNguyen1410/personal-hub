"""CRUD on tasks over HTTP, against a real Postgres."""

import json
import uuid

import pytest
from learning_api import LearningApi

pytestmark = pytest.mark.integration

TASKS = "/v1/tasks"
MISSING = "00000000-0000-4000-8000-000000000404"


async def create(
    api: LearningApi, title: str = "Học Postgres", **extra: object
) -> dict[str, object]:
    response = await api.client.post(TASKS, json={"title": title, **extra}, headers=api.auth())
    assert response.status_code == 201, response.text
    created: dict[str, object] = response.json()
    return created


async def column(api: LearningApi, status: str = "todo", **query: str | int) -> dict[str, object]:
    response = await api.client.get(TASKS, params={"status": status, **query}, headers=api.auth())
    assert response.status_code == 200, response.text
    page: dict[str, object] = response.json()
    return page


async def test_create_then_get_returns_the_same_task(api: LearningApi) -> None:
    created = await create(api, due_date="2026-12-31", description="# Plan")

    fetched = await api.client.get(f"{TASKS}/{created['id']}", headers=api.auth())

    assert fetched.json() == created
    assert created["status"] == "todo"
    assert created["version"] == 1
    assert created["due_date"] == "2026-12-31"
    assert "position" not in created


async def test_new_task_goes_to_the_top_of_its_column(api: LearningApi) -> None:
    first = await create(api, "first")
    second = await create(api, "second")

    page = await column(api)

    assert [t["id"] for t in page["items"]] == [second["id"], first["id"]]  # type: ignore[attr-defined]


async def test_put_replaces_fields_and_increments_version(api: LearningApi) -> None:
    created = await create(api, due_date="2026-12-31")

    response = await api.client.put(
        f"{TASKS}/{created['id']}",
        json={"title": "Đổi tên", "description": "mới", "due_date": None, "version": 1},
        headers=api.auth(),
    )

    body = response.json()
    assert response.status_code == 200
    assert (body["title"], body["description"], body["due_date"]) == ("Đổi tên", "mới", None)
    assert body["version"] == 2


async def test_stale_version_is_409_and_changes_nothing(api: LearningApi) -> None:
    created = await create(api, "original")
    changed = {"title": "tab A", "description": "", "due_date": None, "version": 1}
    await api.client.put(f"{TASKS}/{created['id']}", json=changed, headers=api.auth())

    stale = await api.client.put(
        f"{TASKS}/{created['id']}", json={**changed, "title": "tab B"}, headers=api.auth()
    )

    assert stale.status_code == 409
    assert stale.json()["type"] == "urn:hub:problem:version-conflict"
    current = await api.client.get(f"{TASKS}/{created['id']}", headers=api.auth())
    assert current.json()["title"] == "tab A"


async def test_moving_a_card_does_not_invalidate_an_open_edit(api: LearningApi) -> None:
    created = await create(api)
    opened = (await api.client.get(f"{TASKS}/{created['id']}", headers=api.auth())).json()
    moved = await api.client.post(
        f"{TASKS}/{created['id']}/move",
        json={"status": "doing", "after_id": None},
        headers=api.auth(),
    )
    assert moved.status_code == 200

    saved = await api.client.put(
        f"{TASKS}/{created['id']}",
        json={"title": "edited", "description": "", "due_date": None, "version": opened["version"]},
        headers=api.auth(),
    )

    assert saved.status_code == 200
    assert saved.json()["status"] == "doing"


@pytest.mark.parametrize("method", ["get", "put", "move", "delete"])
async def test_unknown_task_is_404(api: LearningApi, method: str) -> None:
    url = f"{TASKS}/{MISSING}"
    calls = {
        "get": lambda: api.client.get(url, headers=api.auth()),
        "put": lambda: api.client.put(
            url,
            json={"title": "x", "description": "", "due_date": None, "version": 1},
            headers=api.auth(),
        ),
        "move": lambda: api.client.post(
            f"{url}/move", json={"status": "done", "after_id": None}, headers=api.auth()
        ),
        "delete": lambda: api.client.delete(url, headers=api.auth()),
    }

    response = await calls[method]()

    assert response.status_code == 404
    assert response.json()["type"] == "urn:hub:problem:not-found"


@pytest.mark.parametrize("title", ["", "   ", "a\u0000b", "x" * 201, "\ud800"])
async def test_nul_and_blank_titles_are_422_not_500(api: LearningApi, title: str) -> None:
    created = await create(api)
    # WATCH: httpx không mã hoá được surrogate đơn lẻ; json.dumps thoát nó thành "\\ud800" ASCII,
    # đúng thứ một client lạ có thể gửi.
    headers = {**api.auth(), "Content-Type": "application/json"}
    update = {"title": title, "description": "", "due_date": None, "version": 1}

    on_create = await api.client.post(TASKS, content=json.dumps({"title": title}), headers=headers)
    on_update = await api.client.put(
        f"{TASKS}/{created['id']}", content=json.dumps(update), headers=headers
    )

    assert on_create.status_code == on_update.status_code == 422


async def test_nul_in_the_description_is_422(api: LearningApi) -> None:
    response = await api.client.post(
        TASKS, json={"title": "ok", "description": "a\u0000b"}, headers=api.auth()
    )

    assert response.status_code == 422
    assert response.json()["type"] == "urn:hub:problem:invalid-text"


async def test_read_scope_cannot_write(api: LearningApi) -> None:
    created = await create(api)
    read = api.auth("learning:read")
    url = f"{TASKS}/{created['id']}"
    body = {"title": "x", "description": "", "due_date": None, "version": 1}

    statuses = [
        (await api.client.post(TASKS, json={"title": "x"}, headers=read)).status_code,
        (await api.client.put(url, json=body, headers=read)).status_code,
        (
            await api.client.post(
                f"{url}/move", json={"status": "done", "after_id": None}, headers=read
            )
        ).status_code,
        (await api.client.delete(url, headers=read)).status_code,
    ]

    assert statuses == [403, 403, 403, 403]
    assert (await api.client.get(url, headers=read)).status_code == 200


async def test_delete_removes_the_task(api: LearningApi) -> None:
    created = await create(api)

    deleted = await api.client.delete(f"{TASKS}/{created['id']}", headers=api.auth())

    assert deleted.status_code == 204
    assert (await api.client.get(f"{TASKS}/{created['id']}", headers=api.auth())).status_code == 404


async def test_list_pages_through_a_column_without_gaps_or_repeats(api: LearningApi) -> None:
    for number in range(5):
        await create(api, f"task {number}")
    everything = [t["id"] for t in (await column(api, limit=100))["items"]]  # type: ignore[attr-defined]

    seen: list[object] = []
    cursor: str | None = None
    pages = 0
    while True:
        page = await column(api, limit=2, **({"cursor": cursor} if cursor else {}))
        seen.extend(t["id"] for t in page["items"])  # type: ignore[attr-defined]
        pages += 1
        cursor = page["next_cursor"]  # type: ignore[assignment]
        if cursor is None:
            break

    assert pages == 3
    assert seen == everything
    assert len(set(seen)) == 5


async def test_each_column_lists_only_its_own_tasks(api: LearningApi) -> None:
    await create(api, "a", status="todo")
    doing = await create(api, "b", status="doing")

    page = await column(api, "doing")

    assert [t["id"] for t in page["items"]] == [doing["id"]]  # type: ignore[attr-defined]


@pytest.mark.parametrize("limit", [0, 101, -1])
async def test_limit_out_of_range_is_422(api: LearningApi, limit: int) -> None:
    response = await api.client.get(
        TASKS, params={"status": "todo", "limit": limit}, headers=api.auth()
    )

    assert response.status_code == 422


async def test_bad_cursor_is_400(api: LearningApi) -> None:
    response = await api.client.get(
        TASKS, params={"status": "todo", "cursor": "!!!"}, headers=api.auth()
    )

    assert response.status_code == 400
    assert response.json()["type"] == "urn:hub:problem:invalid-cursor"


async def test_status_is_required_and_must_be_known(api: LearningApi) -> None:
    missing = await api.client.get(TASKS, headers=api.auth())
    unknown = await api.client.get(TASKS, params={"status": "later"}, headers=api.auth())

    assert missing.status_code == unknown.status_code == 422


def test_uuid_constant_is_a_valid_uuid() -> None:
    assert uuid.UUID(MISSING)


async def test_write_scope_cannot_read(api: LearningApi) -> None:
    created = await create(api)
    write = api.auth("learning:write")

    statuses = [
        (await api.client.get(TASKS, headers=write)).status_code,
        (await api.client.get(f"{TASKS}/{created['id']}", headers=write)).status_code,
    ]

    assert statuses == [403, 403]
