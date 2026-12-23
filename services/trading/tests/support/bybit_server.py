"""A fake Bybit (and a fake Telegram Bot API) for the observability smoke, standard library only.

It runs inside the `personal-hub-trading:dev` image, mounted from `tests/`, so that the real
`trading-worker` can be made to fail without a key and without the exchange.

`ok`: an empty account that never produces a signal. `fail`: every `/v5/` path answers HTTP 500.
`POST /v5/order/create` always answers 500 and is counted: nothing may ever place an order here.
Control: `POST /__mode` `{"mode": "ok"|"fail"}`, `GET /__calls`, `GET /__messages`.
"""

import json
import sys
import threading
import time
from collections.abc import Sequence
from dataclasses import dataclass, field
from http import HTTPStatus
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any, Final, override
from urllib.parse import parse_qs, urlsplit

PORT: Final = 8080
MODES: Final = ("ok", "fail")
ORDER_CREATE: Final = "/v5/order/create"
EMPTY: Final = {"list": [], "nextPageCursor": ""}
WALLET: Final = {
    "list": [{"totalAvailableBalance": "10000", "coin": [{"coin": "USDT", "equity": "10000"}]}]
}
# What each path answers in `ok` mode; tickers and instruments come from the recorded fixtures.
ANSWERS: Final[dict[str, dict[str, Any]]] = {
    "/v5/position/list": EMPTY,
    "/v5/order/realtime": EMPTY,
    "/v5/order/history": EMPTY,
    "/v5/position/closed-pnl": EMPTY,
    "/v5/order/cancel-all": {"list": [], "success": "1"},
    "/v5/position/set-leverage": {},
    "/v5/account/wallet-balance": WALLET,
    "/v5/market/kline": EMPTY,  # no candles, so no strategy ever fires
}
RECORDED: Final = {"/v5/market/tickers": "tickers", "/v5/market/instruments-info": "instruments"}


@dataclass(slots=True)
class FakeState:
    fixtures: Path
    mode: str = "ok"
    order_create: int = 0
    messages: list[str] = field(default_factory=list)
    lock: threading.Lock = field(default_factory=threading.Lock)


class FakeServer(ThreadingHTTPServer):
    def __init__(self, address: tuple[str, int], fixtures: Path) -> None:
        super().__init__(address, _Handler)
        self.state = FakeState(fixtures=fixtures)


class _Handler(BaseHTTPRequestHandler):
    server: FakeServer

    @override
    def log_message(self, format: str, *args: Any) -> None:
        """Silent: the path of a Telegram call carries the bot token."""

    def do_GET(self) -> None:
        url = urlsplit(self.path)
        state = self.server.state
        if url.path == "/__calls":
            self._json({"mode": state.mode, "order_create": state.order_create})
        elif url.path == "/__messages":
            self._json(state.messages)
        else:
            self._bybit(url.path, {k: v[0] for k, v in parse_qs(url.query).items()})

    def do_POST(self) -> None:
        path = urlsplit(self.path).path
        raw = self.rfile.read(int(self.headers.get("Content-Length") or 0))
        if path == "/__mode":
            self._set_mode(raw)
        elif path.startswith("/bot") and path.endswith("/sendMessage"):
            self._send_message(raw)
        else:
            self._bybit(path, {})

    def _set_mode(self, raw: bytes) -> None:
        mode = json.loads(raw)["mode"]
        if mode not in MODES:
            self._json({"error": "unknown mode"}, HTTPStatus.BAD_REQUEST)
            return
        self.server.state.mode = mode
        self._json({"mode": mode})

    def _send_message(self, raw: bytes) -> None:
        if self.headers.get_content_type() == "application/json":
            body = json.loads(raw)
        else:
            body = {k: v[0] for k, v in parse_qs(raw.decode()).items()}
        with self.server.state.lock:
            self.server.state.messages.append(body["text"])
            message_id = len(self.server.state.messages)
        chat = {"id": int(body["chat_id"]), "type": "private"}
        result = {"message_id": message_id, "date": int(time.time()), "chat": chat}
        self._json({"ok": True, "result": result})

    def _bybit(self, path: str, query: dict[str, str]) -> None:
        state = self.server.state
        if path == ORDER_CREATE:
            with state.lock:
                state.order_create += 1
            self._json({}, HTTPStatus.INTERNAL_SERVER_ERROR)
        elif path not in ANSWERS and path not in RECORDED:
            self._json({}, HTTPStatus.NOT_FOUND)
        elif state.mode == "fail":
            self._json({}, HTTPStatus.INTERNAL_SERVER_ERROR)
        elif path in ANSWERS:
            self._json({"retCode": 0, "retMsg": "OK", "result": ANSWERS[path]})
        else:
            self._recorded(RECORDED[path], query["symbol"])

    def _recorded(self, prefix: str, symbol: str) -> None:
        # Looked up by name among the files, never built from the request into a path.
        files = {p.stem: p for p in self.server.state.fixtures.glob(f"{prefix}_*.json")}
        found = files.get(f"{prefix}_{symbol}")
        if found is None:
            self._json({}, HTTPStatus.NOT_FOUND)
            return
        body = json.loads(found.read_text(encoding="utf-8"))
        body.pop("_source", None)
        self._json(body)

    def _json(self, body: object, status: HTTPStatus = HTTPStatus.OK) -> None:
        data = json.dumps(body).encode()
        self.send_response(status)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)


def create_server(host: str, port: int, fixtures: Path) -> FakeServer:
    return FakeServer((host, port), fixtures)


def main(argv: Sequence[str]) -> int:
    fixtures = Path(argv[0])
    create_server("0.0.0.0", PORT, fixtures).serve_forever()
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
