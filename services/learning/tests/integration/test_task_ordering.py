"""Card order in a column, including the awkward cases: no room left, and racing moves."""

import asyncio
import uuid

import pytest
from learning_api import LearningApi
from sqlalchemy import text

pytestmark = pytest.mark.integration

TASKS = "/v1/tasks"
MOVES_UNTIL_GAP_RUNS_OUT = 40  # the gap of 65 536 halves per move: gone after 16
RACE_ROUNDS = 40


async def create(api: LearningApi, title: str, status: str = "todo") -> str:
    response = await api.client.post(
        TASKS, json={"title": title, "status": status}, headers=api.auth()
    )
    return str(response.json()["id"])


async def move(api: LearningApi, task_id: str, status: str, after_id: str | None) -> int:
    response = await api.client.post(
        f"{TASKS}/{task_id}/move", json={"status": status, "after_id": after_id}, headers=api.auth()
    )
    return response.status_code


async def order(api: LearningApi, status: str) -> list[str]:
    ids: list[str] = []
    cursor: str | None = None
    while True:
        params: dict[str, str | int] = {"status": status, "limit": 100}
        if cursor:
            params["cursor"] = cursor
        page = (await api.client.get(TASKS, params=params, headers=api.auth())).json()
        ids.extend(item["id"] for item in page["items"])
        cursor = page["next_cursor"]
        if cursor is None:
            return ids


async def test_move_places_the_card_after_the_anchor(api: LearningApi) -> None:
    a = await create(api, "a")
    b = await create(api, "b")
    c = await create(api, "c")  # column is now c, b, a
    assert await order(api, "todo") == [c, b, a]

    assert await move(api, a, "todo", None) == 200  # to the top
    assert await order(api, "todo") == [a, c, b]

    assert await move(api, a, "todo", c) == 200  # in the middle
    assert await order(api, "todo") == [c, a, b]

    assert await move(api, a, "todo", b) == 200  # at the bottom
    assert await order(api, "todo") == [c, b, a]

    assert await move(api, c, "doing", None) == 200  # to another column
    assert await order(api, "todo") == [b, a]
    assert await order(api, "doing") == [c]


async def test_anchor_in_another_column_is_409(api: LearningApi) -> None:
    a = await create(api, "a")
    elsewhere = await create(api, "elsewhere", status="done")

    response = await api.client.post(
        f"{TASKS}/{a}/move", json={"status": "todo", "after_id": elsewhere}, headers=api.auth()
    )

    assert response.status_code == 409
    assert response.json()["type"] == "urn:hub:problem:stale-position"
    assert await order(api, "todo") == [a]
    assert await order(api, "done") == [elsewhere]


async def test_unknown_anchor_is_409(api: LearningApi) -> None:
    a = await create(api, "a")

    assert await move(api, a, "todo", str(uuid.uuid4())) == 409


async def test_moving_after_itself_is_422(api: LearningApi) -> None:
    a = await create(api, "a")

    assert await move(api, a, "todo", a) == 422


async def test_forty_moves_into_the_same_slot_keep_the_order(api: LearningApi) -> None:
    anchor = await create(api, "anchor")
    last = await create(api, "last")  # column is now last, anchor
    assert await move(api, anchor, "todo", None) == 200  # anchor, last
    movers = [await create(api, f"m{n}", status="doing") for n in range(MOVES_UNTIL_GAP_RUNS_OUT)]

    for mover in movers:
        assert await move(api, mover, "todo", anchor) == 200

    # Each card lands right after the anchor, so the last mover is first behind it.
    assert await order(api, "todo") == [anchor, *reversed(movers), last]


async def test_concurrent_moves_keep_positions_unique_and_lose_nothing(api: LearningApi) -> None:
    anchor = await create(api, "anchor")
    movers = [await create(api, f"m{n}", status="doing") for n in range(10)]

    results = await asyncio.gather(*(move(api, m, "todo", anchor) for m in movers))

    assert results == [200] * 10
    assert sorted(await order(api, "todo")) == sorted([anchor, *movers])
    async with api.engine.connect() as conn:
        distinct = (
            await conn.execute(
                text(
                    "SELECT count(DISTINCT position), count(*) "
                    "FROM learning.tasks WHERE status = 'todo'"
                )
            )
        ).one()
    assert tuple(distinct) == (11, 11)


async def test_move_racing_a_delete_is_200_or_404_never_500(api: LearningApi) -> None:
    for _ in range(RACE_ROUNDS):
        victim = await create(api, "victim", status="doing")
        deleting = api.client.delete(f"{TASKS}/{victim}", headers=api.auth())

        moved, deleted = await asyncio.gather(move(api, victim, "todo", None), deleting)

        assert moved in (200, 404)
        assert deleted.status_code in (204, 404)
