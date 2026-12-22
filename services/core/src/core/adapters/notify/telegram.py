"""`Notifier` that asks `telegram-bot` to send the message (only the bot holds the bot token)."""

from collections.abc import Callable, Mapping
from typing import Final

import httpx

from core.application.notifications import describe
from core.domain.errors import NotifyFailed
from core.domain.notifications import Severity

ICONS: Final[Mapping[str, str]] = {"info": "ℹ️", "warning": "⚠️", "critical": "🚨"}
ACCEPTED: Final = 202


class TelegramNotifier:
    def __init__(
        self,
        http: httpx.AsyncClient,
        url: str,
        token: Callable[[], str],
        *,
        timeout_seconds: float,
    ) -> None:
        """`token` returns a fresh service token with `telegram:send` (core signs its own)."""
        self._http = http
        self._endpoint = f"{url.rstrip('/')}/v1/messages"
        self._token = token
        self._timeout = timeout_seconds

    async def notify(
        self, event: str, *, severity: Severity, details: Mapping[str, object]
    ) -> None:
        message = describe(event, details=details)
        body: dict[str, object] = {"text": f"{ICONS[severity]} {message.title}\n{message.body}"}
        if message.approval_id is not None:
            body["approval_id"] = str(message.approval_id)
        try:
            # WATCH: timeout ngắn (mặc định 3 s): login chờ kênh này, bot treo không được kéo theo.
            response = await self._http.post(
                self._endpoint,
                json=body,
                headers={"Authorization": f"Bearer {self._token()}"},
                timeout=self._timeout,
            )
        except httpx.HTTPError as err:
            message_text = f"telegram-bot unreachable: {type(err).__name__}"
            raise NotifyFailed(message_text) from err
        if response.status_code != ACCEPTED:
            message_text = f"telegram-bot answered {response.status_code}"
            raise NotifyFailed(message_text)
