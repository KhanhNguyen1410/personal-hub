"""A fake public Bybit (and a fake Telegram Bot API) for the smokes, standard library only.

It runs inside the `personal-hub-trading:dev` image, mounted from `tests/`, so that the real
`trading-worker` can be driven to a stop or a target, and made to fail, without the internet.

`ok`: a price per pair that stays until `POST /__price`, and one-minute candles made from it. Other
intervals have no candles, so no strategy ever fires. `fail`: every market path answers HTTP 500.
Anything that is not a plain `GET /v5/market/*` is refused and remembered: paper trading must never
ask for more.
Control: `POST /__mode` `{"mode": "ok"|"fail"}`, `POST /__price` `{"symbol", "price"}`,
`GET /__calls`, `GET /__messages`.
"""

import json
import sys
import threading
import time
from collections.abc import Sequence
from dataclasses import dataclass, field
from decimal import Decimal
from http import HTTPStatus
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any, Final, override
from urllib.parse import parse_qs, urlsplit

PORT: Final = 8080
MODES: Final = ("ok", "fail")
MARKET: Final = "/v5/market/"
KLINE: Final = "/v5/market/kline"
TICKERS: Final = "/v5/market/tickers"
INSTRUMENTS: Final = "/v5/market/instruments-info"
MINUTE_MS: Final = 60_000
DEFAULT_LIMIT: Final = 200
VOLUME: Final = "1"


def now_ms() -> int:
    return time.time_ns() // 1_000_000


@dataclass(slots=True)
class PriceLog:
    """Every price of one pair since the server started; the first holds for all time before."""

    changes: list[tuple[int, Decimal]]

    def last(self) -> Decimal:
        return self.changes[-1][1]

    def candle(self, open_ms: int) -> list[str]:
        """The minute from `open_ms`, as a row of Bybit's kline answer."""
        before = [price for at, price in self.changes if at < open_ms]
        inside = [price for at, price in self.changes if open_ms <= at < open_ms + MINUTE_MS]
        prices = [before[-1] if before else self.changes[0][1], *inside]
        row = (prices[0], max(prices), min(prices), prices[-1])
        return [str(open_ms), *(format(p, "f") for p in row), VOLUME, VOLUME]


@dataclass(slots=True)
class FakeState:
    fixtures: Path
    prices: dict[str, PriceLog]
    mode: str = "ok"
    refused: list[str] = field(default_factory=list)  # "METHOD path" of what is not market data
    signed: int = 0  # requests that carried an exchange key or signature
    messages: list[str] = field(default_factory=list)
    lock: threading.Lock = field(default_factory=threading.Lock)


def recorded(fixtures: Path, prefix: str) -> dict[str, dict[str, Any]]:
    """The recorded answers `<prefix>_<SYMBOL>.json`, by symbol."""
    found = {}
    for path in fixtures.glob(f"{prefix}_*.json"):
        body = json.loads(path.read_text(encoding="utf-8"))
        body.pop("_source", None)
        found[path.stem.removeprefix(f"{prefix}_")] = body
    return found


class FakeServer(ThreadingHTTPServer):
    def __init__(self, address: tuple[str, int], fixtures: Path) -> None:
        super().__init__(address, _Handler)
        prices = {
            symbol: PriceLog([(0, Decimal(body["result"]["list"][0]["lastPrice"]))])
            for symbol, body in recorded(fixtures, "tickers").items()
        }
        self.state = FakeState(fixtures=fixtures, prices=prices)


class _Handler(BaseHTTPRequestHandler):
    server: FakeServer

    @override
    def log_message(self, format: str, *args: Any) -> None:
        """Silent: the path of a Telegram call carries the bot token."""

    def do_GET(self) -> None:
        url = urlsplit(self.path)
        state = self.server.state
        if url.path == "/__calls":
            self._json({"mode": state.mode, "refused": state.refused, "signed": state.signed})
        elif url.path == "/__messages":
            self._json(state.messages)
        elif url.path.startswith(MARKET):
            self._market(url.path, {k: v[0] for k, v in parse_qs(url.query).items()})
        else:
            self._refuse(url.path)

    def do_POST(self) -> None:
        path = urlsplit(self.path).path
        raw = self.rfile.read(int(self.headers.get("Content-Length") or 0))
        if path == "/__mode":
            self._set_mode(raw)
        elif path == "/__price":
            self._set_price(raw)
        elif path.startswith("/bot") and path.endswith("/sendMessage"):
            self._send_message(raw)
        else:
            self._refuse(path)

    # --- control ---------------------------------------------------------------------------
    def _set_mode(self, raw: bytes) -> None:
        mode = json.loads(raw)["mode"]
        if mode not in MODES:
            self._json({"error": "unknown mode"}, HTTPStatus.BAD_REQUEST)
            return
        self.server.state.mode = mode
        self._json({"mode": mode})

    def _set_price(self, raw: bytes) -> None:
        body = json.loads(raw)
        log = self.server.state.prices.get(body["symbol"])
        if log is None:
            self._json({"error": "unknown symbol"}, HTTPStatus.BAD_REQUEST)
            return
        with self.server.state.lock:
            log.changes.append((now_ms(), Decimal(body["price"])))
        self._json({"symbol": body["symbol"], "price": body["price"]})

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

    # --- the exchange ----------------------------------------------------------------------
    def _refuse(self, path: str) -> None:
        with self.server.state.lock:
            self.server.state.refused.append(f"{self.command} {path}")
        self._json({}, HTTPStatus.NOT_FOUND)

    def _market(self, path: str, query: dict[str, str]) -> None:
        state = self.server.state
        if any(name.lower().startswith("x-bapi") for name in self.headers):
            with state.lock:
                state.signed += 1
        symbol = query.get("symbol", "")
        if path not in {KLINE, TICKERS, INSTRUMENTS}:
            self._refuse(path)
        elif state.mode == "fail":
            self._json({}, HTTPStatus.INTERNAL_SERVER_ERROR)
        elif symbol not in state.prices:
            self._answer([])
        elif path == KLINE:
            self._answer(self._candles(state.prices[symbol], query))
        elif path == TICKERS:
            self._answer(
                [{"symbol": symbol, "lastPrice": format(state.prices[symbol].last(), "f")}]
            )
        else:
            self._json({**recorded(state.fixtures, "instruments")[symbol], "time": now_ms()})

    def _candles(self, log: PriceLog, query: dict[str, str]) -> list[list[str]]:
        """Newest first, the running minute included, like Bybit."""
        if query["interval"] != "1":
            return []
        now = now_ms()
        newest = min(int(query.get("end", now)), now) // MINUTE_MS * MINUTE_MS
        limit = int(query.get("limit", DEFAULT_LIMIT))
        oldest = max(int(query.get("start", 0)), newest - (limit - 1) * MINUTE_MS)
        return [log.candle(at) for at in range(newest, oldest - 1, -MINUTE_MS)]

    def _answer(self, rows: Sequence[object]) -> None:
        self._json({"retCode": 0, "retMsg": "OK", "result": {"list": rows}, "time": now_ms()})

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
