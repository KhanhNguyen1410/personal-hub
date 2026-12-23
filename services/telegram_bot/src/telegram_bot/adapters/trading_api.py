"""`TradingApi` over HTTP: `POST {trading}/v1/kill-switch` with a service token."""

from typing import Final

import httpx

from hub_common.auth import AuthError
from telegram_bot.application.ports import KillResult
from telegram_bot.domain.errors import TradingUnavailable

ACCEPTED: Final = 202
NOT_STARTED: Final = "urn:hub:problem:kill-switch-not-started"


class TradingKillApi:
    def __init__(self, http: httpx.AsyncClient) -> None:
        """`http` has `base_url` = trading and `auth` = ServiceTokenAuth (scope `trading:kill`)."""
        self._http = http

    async def activate_kill_switch(self) -> KillResult:
        try:
            response = await self._http.post("/v1/kill-switch")
        except (httpx.HTTPError, AuthError) as err:
            message = f"trading unreachable: {type(err).__name__}"
            raise TradingUnavailable(message) from err
        if response.status_code == ACCEPTED:
            return KillResult.STARTED
        if _problem_type(response) == NOT_STARTED:
            return KillResult.NOT_STARTED
        message = f"trading answered {response.status_code}"
        raise TradingUnavailable(message)


def _problem_type(response: httpx.Response) -> object:
    try:
        body = response.json()
    except ValueError:
        return None
    return body.get("type") if isinstance(body, dict) else None
