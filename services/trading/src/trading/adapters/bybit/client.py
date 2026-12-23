"""Signed HTTP client for the Bybit v5 REST API (testnet). The only code that touches the wire."""

import json
from collections.abc import Callable
from dataclasses import dataclass
from datetime import UTC, datetime
from decimal import Decimal
from typing import Any, Final
from urllib.parse import urlencode

import httpx
from opentelemetry import trace
from opentelemetry.trace import Span, Status, StatusCode

from trading.adapters.bybit.errors import check_body, error_for
from trading.adapters.bybit.signing import sign
from trading.domain.errors import ExchangeAuthFailed, ExchangeError, ExchangeUnavailable
from trading.secrets import BybitCredentials
from trading.settings import TradingSettings

SERVER_ERROR_FLOOR: Final = 500
CLIENT_ERROR_FLOOR: Final = 400
# 403 is Bybit's IP rate limit (and CloudFront's block page); 429 is the generic form.
BUSY_STATUSES: Final = frozenset({403, 429})
UNAUTHORIZED: Final = 401
MS_PER_SECOND: Final = 1000

tracer = trace.get_tracer(__name__)

Params = dict[str, str]
Body = dict[str, Any]


@dataclass(frozen=True, slots=True, kw_only=True)
class Call:
    """One request to Bybit; `private` calls are signed."""

    method: str
    path: str
    params: Params | None = None
    body: Body | None = None
    private: bool = False


class BybitClient:
    """One `httpx.AsyncClient` for the exchange.

    Errors never include headers or the signed string: only method, path and exception type.
    """

    def __init__(
        self,
        settings: TradingSettings,
        credentials: BybitCredentials | None,
        *,
        now: Callable[[], datetime] = lambda: datetime.now(UTC),
    ) -> None:
        self._credentials = credentials
        self._recv_window_ms = settings.recv_window_ms
        self._now = now
        # Chỉ `record-fixtures` đặt tap, để ghi lại thân phản hồi thô của sàn.
        self.tap: Callable[[str, str, dict[str, Any]], None] | None = None
        self._http = httpx.AsyncClient(
            base_url=settings.bybit_base_url, timeout=settings.request_timeout_seconds
        )

    async def aclose(self) -> None:
        await self._http.aclose()

    def secret_values(self) -> tuple[str, ...]:
        """Key and secret, for the fixture recorder to prove neither leaked."""
        if self._credentials is None:
            return ()
        return (
            self._credentials.api_key.get_secret_value(),
            self._credentials.api_secret.get_secret_value(),
        )

    async def get(
        self, path: str, params: Params | None = None, *, private: bool = False
    ) -> dict[str, Any]:
        body = await self.send(Call(method="GET", path=path, params=params, private=private))
        return check_body(body)

    async def post(self, path: str, body: Body) -> dict[str, Any]:
        sent = await self.send(Call(method="POST", path=path, body=body, private=True))
        return check_body(sent)

    async def send(self, call: Call) -> dict[str, Any]:
        """One request; returns the parsed body without judging Bybit's `retCode`."""
        # WATCH: span viết tay, không dùng instrumentation của httpx: nó ghi cả query và gửi
        # `traceparent` ra sàn. `record_exception` tắt vì traceback kéo theo lỗi gốc của httpx.
        with tracer.start_as_current_span(
            f"bybit {call.method} {call.path}",
            kind=trace.SpanKind.CLIENT,
            attributes={"http.request.method": call.method, "url.path": call.path},
            record_exception=False,
            set_status_on_exception=False,
        ) as span:
            try:
                return await self._send(call, span)
            except ExchangeError as err:
                span.set_status(Status(StatusCode.ERROR, f"{type(err).__name__}: {err}"))
                raise

    async def _send(self, call: Call, span: Span) -> dict[str, Any]:
        method, path = call.method, call.path
        query = urlencode(call.params) if call.params else ""
        # WATCH: chữ ký tính trên đúng chuỗi query / thân này, nên gửi chính các byte này, không để
        # httpx tự serialize lại.
        content = json.dumps(call.body, separators=(",", ":")) if call.body is not None else ""
        headers = self._auth_headers(query or content) if call.private else {}
        if content:
            headers["Content-Type"] = "application/json"
        url = f"{path}?{query}" if query else path
        try:
            response = await self._http.request(
                method, url, content=content.encode() or None, headers=headers
            )
        except httpx.HTTPError as err:
            msg = f"{method} {path}: {type(err).__name__}"
            raise ExchangeUnavailable(msg) from err
        span.set_attribute("http.response.status_code", response.status_code)
        parsed = self._parse(method, path, response)
        span.set_attribute("bybit.ret_code", parsed["retCode"])
        if self.tap is not None:
            self.tap(method, path, parsed)
        return parsed

    def _auth_headers(self, payload: str) -> dict[str, str]:
        if self._credentials is None:
            msg = "no Bybit credentials configured"
            raise ExchangeAuthFailed(msg)
        timestamp_ms = int(self._now().timestamp() * MS_PER_SECOND)
        api_key = self._credentials.api_key.get_secret_value()
        signature = sign(
            secret=self._credentials.api_secret,
            timestamp_ms=timestamp_ms,
            api_key=api_key,
            recv_window_ms=self._recv_window_ms,
            payload=payload,
        )
        return {
            "X-BAPI-API-KEY": api_key,
            "X-BAPI-SIGN": signature,
            "X-BAPI-TIMESTAMP": str(timestamp_ms),
            "X-BAPI-RECV-WINDOW": str(self._recv_window_ms),
        }

    @staticmethod
    def _parse(method: str, path: str, response: httpx.Response) -> dict[str, Any]:
        status = response.status_code
        if status >= SERVER_ERROR_FLOOR or status in BUSY_STATUSES:
            msg = f"{method} {path}: HTTP {status}"
            raise ExchangeUnavailable(msg, code=str(status))
        if status == UNAUTHORIZED:
            msg = f"{method} {path}: HTTP {status}"
            raise ExchangeAuthFailed(msg, code=str(status))
        try:
            # WATCH: số JSON có phần thập phân thành Decimal, không bao giờ qua float.
            body = response.json(parse_float=Decimal)
        except ValueError as err:
            msg = f"{method} {path}: answer is not JSON (HTTP {status})"
            raise ExchangeUnavailable(msg, code=str(status)) from err
        if not isinstance(body, dict) or "retCode" not in body:
            msg = f"{method} {path}: unexpected answer (HTTP {status})"
            # WATCH: 2xx mà không phải phong bì Bybit (proxy, câu trả lời cụt): request ĐÃ tới nơi,
            # nên là "không rõ" (lệnh thành OrderOutcomeUnknown), không phải "chắc chắn bị từ chối".
            if status < CLIENT_ERROR_FLOOR:
                raise ExchangeUnavailable(msg, code=str(status))
            raise error_for(status, msg)
        return body
