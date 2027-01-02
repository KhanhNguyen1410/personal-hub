"""`/health/ready` of the other services."""

import httpx
import pytest

from ops.adapters.service_probe import HttpServiceProbe


def probe(handler: httpx.MockTransport) -> HttpServiceProbe:
    return HttpServiceProbe(httpx.AsyncClient(transport=handler))


async def test_a_ready_service_is_asked_inside_the_network() -> None:
    asked: list[str] = []

    def answer(request: httpx.Request) -> httpx.Response:
        asked.append(str(request.url))
        return httpx.Response(200)

    assert await probe(httpx.MockTransport(answer)).is_ready("learning") is True
    assert asked == ["http://learning:8000/health/ready"]


async def test_a_service_that_says_503_is_not_ready() -> None:
    assert await probe(httpx.MockTransport(lambda _: httpx.Response(503))).is_ready("core") is False


@pytest.mark.parametrize("error", [httpx.ConnectError("refused"), httpx.ReadTimeout("slow")])
async def test_a_service_that_does_not_answer_is_not_ready(error: httpx.HTTPError) -> None:
    def fail(_: httpx.Request) -> httpx.Response:
        raise error

    assert await probe(httpx.MockTransport(fail)).is_ready("core") is False
