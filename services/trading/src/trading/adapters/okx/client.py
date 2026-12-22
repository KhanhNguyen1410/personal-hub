"""Signed HTTP client for OKX v5 REST (Demo Trading). The only code that touches the wire."""

import json
from collections.abc import Callable
from dataclasses import dataclass
from datetime import UTC, datetime
from typing import Any, Final
from urllib.parse import urlencode

import httpx

from trading.adapters.okx.errors import check_body, error_for
from trading.adapters.okx.signing import okx_timestamp, sign
from trading.domain.errors import ExchangeAuthFailed, ExchangeUnavailable
from trading.secrets import OkxCredentials
from trading.settings import TradingSettings

SERVER_ERROR_FLOOR: Final = 500
TOO_MANY_REQUESTS: Final = 429
DEMO_HEADER: Final = "x-simulated-trading"

Params = dict[str, str]
Body = dict[str, Any] | list[Any]


@dataclass(frozen=True, slots=True, kw_only=True)
class Call:
    """One request to OKX; `private` calls are signed."""

    method: str
    path: str
    params: Params | None = None
    body: Body | None = None
    private: bool = False


class OkxClient:
    """One `httpx.AsyncClient` for the exchange; every request carries the demo header.

    Errors never include headers or the signed string: only method, path and exception type.
    """

    def __init__(
        self,
        settings: TradingSettings,
        credentials: OkxCredentials | None,
        *,
        now: Callable[[], datetime] = lambda: datetime.now(UTC),
    ) -> None:
        self._credentials = credentials
        self._now = now
        # Chỉ `record-fixtures` đặt tap, để ghi lại thân phản hồi thô của sàn.
        self.tap: Callable[[str, str, dict[str, Any]], None] | None = None
        # LEARN: P4 chỉ có demo nên header gắn cứng cho mọi request; settings đã từ chối `live`.
        self._http = httpx.AsyncClient(
            base_url=settings.okx_base_url,
            timeout=settings.request_timeout_seconds,
            headers={DEMO_HEADER: "1"},
        )

    async def aclose(self) -> None:
        await self._http.aclose()

    def secret_values(self) -> tuple[str, ...]:
        """Key, secret and passphrase, for the fixture recorder to prove none of them leaked."""
        if self._credentials is None:
            return ()
        credentials = self._credentials
        return (
            credentials.api_key.get_secret_value(),
            credentials.api_secret.get_secret_value(),
            credentials.api_passphrase.get_secret_value(),
        )

    async def get(
        self, path: str, params: Params | None = None, *, private: bool = False
    ) -> list[Any]:
        body = await self.send(Call(method="GET", path=path, params=params, private=private))
        return check_body(body)

    async def post(self, path: str, body: Body) -> list[Any]:
        sent = await self.send(Call(method="POST", path=path, body=body, private=True))
        return check_body(sent)

    async def send(self, call: Call) -> dict[str, Any]:
        """One request; returns the parsed body without judging OKX's `code`."""
        method, path = call.method, call.path
        request_path = f"{path}?{urlencode(call.params, safe=',')}" if call.params else path
        # WATCH: chữ ký tính trên đúng chuỗi này, nên gửi chính các byte này, không để httpx tự
        # serialize lại.
        content = json.dumps(call.body, separators=(",", ":")) if call.body is not None else ""
        headers = self._auth_headers(method, request_path, content) if call.private else {}
        if content:
            headers["Content-Type"] = "application/json"
        try:
            response = await self._http.request(
                method, request_path, content=content.encode() or None, headers=headers
            )
        except httpx.HTTPError as err:
            msg = f"{method} {path}: {type(err).__name__}"
            raise ExchangeUnavailable(msg) from err
        parsed = self._parse(method, path, response)
        if self.tap is not None:
            self.tap(method, path, parsed)
        return parsed

    def _auth_headers(self, method: str, request_path: str, content: str) -> dict[str, str]:
        if self._credentials is None:
            msg = "no OKX credentials configured"
            raise ExchangeAuthFailed(msg)
        timestamp = okx_timestamp(self._now())
        signature = sign(
            secret=self._credentials.api_secret,
            timestamp=timestamp,
            method=method,
            request_path=request_path,
            body=content,
        )
        return {
            "OK-ACCESS-KEY": self._credentials.api_key.get_secret_value(),
            "OK-ACCESS-SIGN": signature,
            "OK-ACCESS-TIMESTAMP": timestamp,
            "OK-ACCESS-PASSPHRASE": self._credentials.api_passphrase.get_secret_value(),
        }

    @staticmethod
    def _parse(method: str, path: str, response: httpx.Response) -> dict[str, Any]:
        status = response.status_code
        if status >= SERVER_ERROR_FLOOR or status == TOO_MANY_REQUESTS:
            msg = f"{method} {path}: HTTP {status}"
            raise ExchangeUnavailable(msg, code=str(status))
        try:
            body = response.json()
        except ValueError as err:
            msg = f"{method} {path}: answer is not JSON (HTTP {status})"
            raise ExchangeUnavailable(msg, code=str(status)) from err
        if not isinstance(body, dict) or "code" not in body:
            raise error_for(str(status), f"{method} {path}: unexpected answer")
        return body
