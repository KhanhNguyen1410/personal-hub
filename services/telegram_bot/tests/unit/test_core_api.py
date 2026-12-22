"""`CoreApprovalApi` maps core's answers to `DecisionResult`."""

import json
import uuid

import httpx
import pytest

from telegram_bot.adapters.core_api import CoreApprovalApi
from telegram_bot.application.ports import DecisionResult
from telegram_bot.domain.callbacks import Verdict
from telegram_bot.domain.errors import CoreUnavailable

CORE = "http://core:8000"
APPROVAL = uuid.UUID(int=3)


def problem(status: int, slug: str) -> httpx.Response:
    return httpx.Response(status, json={"type": f"urn:hub:problem:{slug}", "status": status})


def api(response: httpx.Response, seen: list[httpx.Request] | None = None) -> CoreApprovalApi:
    def handle(request: httpx.Request) -> httpx.Response:
        if seen is not None:
            seen.append(request)
        return response

    return CoreApprovalApi(httpx.AsyncClient(base_url=CORE, transport=httpx.MockTransport(handle)))


async def test_reject_posts_the_decision_to_core() -> None:
    seen: list[httpx.Request] = []

    result = await api(httpx.Response(200, json={"status": "rejected"}), seen).decide(
        APPROVAL, Verdict.REJECT
    )

    assert result is DecisionResult.APPLIED
    assert str(seen[0].url) == f"{CORE}/v1/approvals/{APPROVAL}/decision"
    assert json.loads(seen[0].content) == {"decision": "reject"}


@pytest.mark.parametrize(
    ("response", "expected"),
    [
        (problem(409, "approval-already-decided"), DecisionResult.ALREADY_DECIDED),
        (problem(409, "approval-expired"), DecisionResult.EXPIRED),
        (problem(404, "approval-not-found"), DecisionResult.NOT_FOUND),
    ],
)
async def test_core_answers_map_to_results(
    response: httpx.Response, expected: DecisionResult
) -> None:
    assert await api(response).decide(APPROVAL, Verdict.APPROVE) is expected


@pytest.mark.parametrize(
    "response",
    [httpx.Response(503), problem(403, "insufficient-scope"), httpx.Response(409, text="?")],
)
async def test_other_answers_are_core_unavailable(response: httpx.Response) -> None:
    with pytest.raises(CoreUnavailable):
        await api(response).decide(APPROVAL, Verdict.APPROVE)


async def test_network_error_is_core_unavailable() -> None:
    def refuse(request: httpx.Request) -> httpx.Response:
        raise httpx.ConnectTimeout("slow", request=request)

    client = httpx.AsyncClient(base_url=CORE, transport=httpx.MockTransport(refuse))

    with pytest.raises(CoreUnavailable):
        await CoreApprovalApi(client).decide(APPROVAL, Verdict.APPROVE)
