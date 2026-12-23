"""`TradingKillApi`: `POST /v1/kill-switch` with the bot's service token."""

import httpx
import pytest

from hub_common.auth import ServiceClientSettings, ServiceTokenAuth, ServiceTokenProvider
from telegram_bot.adapters.trading_api import TradingKillApi
from telegram_bot.application.ports import KillResult
from telegram_bot.domain.errors import TradingUnavailable

TRADING = "http://trading:8000"


def api(response: httpx.Response, seen: list[httpx.Request] | None = None) -> TradingKillApi:
    def handle(request: httpx.Request) -> httpx.Response:
        if request.url.host == "core":
            return httpx.Response(200, json={"access_token": "svc-token", "expires_in": 900})
        if seen is not None:
            seen.append(request)
        return response

    transport = httpx.MockTransport(handle)
    client = ServiceClientSettings.model_validate(
        {
            "token_url": "http://core:8000/v1/auth/token",
            "client_id": "telegram-bot",
            "client_secret": "s",
        }
    )
    provider = ServiceTokenProvider(httpx.AsyncClient(transport=transport), client)
    return TradingKillApi(
        httpx.AsyncClient(base_url=TRADING, auth=ServiceTokenAuth(provider), transport=transport)
    )


async def test_kill_confirmation_calls_trading_with_service_token() -> None:
    seen: list[httpx.Request] = []
    body = {"halted": True, "halt_id": "h", "workflow_id": "w"}

    result = await api(httpx.Response(202, json=body), seen).activate_kill_switch()

    assert result is KillResult.STARTED
    assert seen[0].method == "POST"
    assert str(seen[0].url) == f"{TRADING}/v1/kill-switch"
    assert seen[0].headers["Authorization"] == "Bearer svc-token"


async def test_503_not_started_means_halted_without_a_workflow() -> None:
    response = httpx.Response(503, json={"type": "urn:hub:problem:kill-switch-not-started"})

    assert await api(response).activate_kill_switch() is KillResult.NOT_STARTED


@pytest.mark.parametrize(
    "response",
    [httpx.Response(503, text="bad gateway"), httpx.Response(403), httpx.Response(500)],
)
async def test_other_answers_are_trading_unavailable(response: httpx.Response) -> None:
    with pytest.raises(TradingUnavailable):
        await api(response).activate_kill_switch()


async def test_network_error_is_trading_unavailable() -> None:
    def refuse(request: httpx.Request) -> httpx.Response:
        message = "slow"
        raise httpx.ReadTimeout(message, request=request)

    client = httpx.AsyncClient(base_url=TRADING, transport=httpx.MockTransport(refuse))

    with pytest.raises(TradingUnavailable):
        await TradingKillApi(client).activate_kill_switch()
