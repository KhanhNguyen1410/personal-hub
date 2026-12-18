from uuid import UUID, uuid4

import pytest
from httpx import AsyncClient


async def test_generates_request_id_when_missing(client: AsyncClient) -> None:
    response = await client.get("/ok")

    assert UUID(response.headers["X-Request-Id"])


async def test_keeps_valid_incoming_request_id(client: AsyncClient) -> None:
    request_id = str(uuid4())

    response = await client.get("/ok", headers={"X-Request-Id": request_id})

    assert response.headers["X-Request-Id"] == request_id


@pytest.mark.parametrize("bad", ["", "abc", "x" * 200, "1; DROP TABLE"])
async def test_replaces_invalid_request_id(client: AsyncClient, bad: str) -> None:
    response = await client.get("/ok", headers={"X-Request-Id": bad})

    returned = response.headers["X-Request-Id"]
    assert returned != bad
    assert UUID(returned)


async def test_each_request_without_id_gets_a_different_one(client: AsyncClient) -> None:
    first = await client.get("/ok")
    second = await client.get("/ok")

    assert first.headers["X-Request-Id"] != second.headers["X-Request-Id"]
