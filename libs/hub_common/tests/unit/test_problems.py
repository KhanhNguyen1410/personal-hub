import json

import pytest
from httpx import AsyncClient

PROBLEM_JSON = "application/problem+json"


async def test_mapped_exception_becomes_problem_json(client: AsyncClient) -> None:
    response = await client.get("/boom-mapped")

    assert response.status_code == 404
    assert response.headers["content-type"] == PROBLEM_JSON
    assert response.json() == {
        "type": "urn:hub:problem:thing-not-found",
        "title": "Thing not found",
        "status": 404,
        "detail": "thing 7 not found",
        "instance": "/boom-mapped",
        "request_id": response.headers["X-Request-Id"],
    }


async def test_http_exception_uses_its_own_status(client: AsyncClient) -> None:
    response = await client.get("/boom-http")

    body = response.json()
    assert response.status_code == 403
    assert response.headers["content-type"] == PROBLEM_JSON
    assert body["type"] == "urn:hub:problem:http-403"
    assert body["detail"] == "no entry"


async def test_unknown_route_is_a_problem_with_404(client: AsyncClient) -> None:
    response = await client.get("/nowhere")

    assert response.status_code == 404
    assert response.json()["type"] == "urn:hub:problem:http-404"


async def test_unexpected_exception_hides_details(
    client: AsyncClient, capsys: pytest.CaptureFixture[str]
) -> None:
    response = await client.get("/boom")

    assert response.status_code == 500
    assert response.headers["content-type"] == PROBLEM_JSON
    assert "hunter2" not in response.text
    body = response.json()
    assert body["type"] == "urn:hub:problem:internal-error"
    assert body["detail"] == "Unexpected error"
    logged = capsys.readouterr().out
    assert "exception" in logged
    assert body["request_id"] in logged


async def test_validation_error_is_422_problem_without_echoing_input(client: AsyncClient) -> None:
    response = await client.post("/items", json={"quantity": "secret-token-abc"})

    body = response.json()
    assert response.status_code == 422
    assert response.headers["content-type"] == PROBLEM_JSON
    assert body["type"] == "urn:hub:problem:validation-error"
    assert "quantity" in json.dumps(body["detail"])
    assert "secret-token-abc" not in response.text


async def test_problem_carries_request_id_of_the_incoming_header(client: AsyncClient) -> None:
    request_id = "6f1c1f0e-4d63-4c52-9c36-5d0a0e0c9a11"

    response = await client.get("/boom-mapped", headers={"X-Request-Id": request_id})

    assert response.json()["request_id"] == request_id
