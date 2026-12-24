"""Public Bybit market data: prices, candles and instrument rules. `GET` only, never a key."""

import asyncio
from collections.abc import Callable, Iterator, Sequence
from contextlib import contextmanager
from dataclasses import dataclass
from datetime import datetime, timedelta
from decimal import Decimal, InvalidOperation
from typing import Any, Final

import httpx
import structlog
from opentelemetry import trace
from opentelemetry.trace import Span, Status, StatusCode

from trading.adapters.bybit.parsing import (
    CATEGORY,
    candle_from_row,
    from_ms,
    is_closed,
    parse_instrument,
    to_ms,
)
from trading.domain.errors import (
    ExchangeError,
    ExchangeRejected,
    ExchangeUnavailable,
    is_rate_limited,
)
from trading.domain.market import Candle, CandleInterval, InstrumentRules, Quote

KLINE: Final = "/v5/market/kline"
TICKERS: Final = "/v5/market/tickers"
INSTRUMENTS: Final = "/v5/market/instruments-info"
# Most rows Bybit returns for one kline request.
MAX_CANDLES: Final = 1000
MINUTE: Final = timedelta(minutes=1)
# WATCH: sync chạy đúng giây 0 của mỗi phút. Nến vừa đóng tức thì có thể chưa gồm những khớp lệnh
# cuối; đọc rồi đánh dấu "đã xét" là mất cú chạm SL đó vĩnh viễn. Chờ thêm một nhịp thì không sao.
CLOSE_GRACE: Final = timedelta(seconds=2)
# Bybit counts requests in windows of one to five seconds. Longer waits belong to the callers: some
# activities have 15 seconds for everything.
BUSY_PAUSES: Final = (1.0, 2.0)
# What a malformed answer raises while it is being parsed.
_MALFORMED: Final = (ValueError, KeyError, IndexError, TypeError, AttributeError, InvalidOperation)

log = structlog.get_logger()
tracer = trace.get_tracer(__name__)

Params = dict[str, str]


@dataclass(frozen=True, slots=True, kw_only=True)
class _Answer:
    """Rows of one response, and Bybit's own clock when it was written."""

    rows: list[Any]
    server_time: datetime | None


@dataclass(frozen=True, slots=True, kw_only=True)
class _Kline:
    """Candles of one response, oldest first; `as_of` is a time no later than either clock."""

    candles: list[Candle]
    as_of: datetime


class PublicMarketData:
    """`MarketFeed` over `/v5/market/*`.

    Every failure is `ExchangeUnavailable`; its text has the path, never the host or the query. A
    "too many requests" answer is asked again after each of `busy_pauses`, then it is a failure too.
    """

    def __init__(
        self,
        http: httpx.AsyncClient,
        *,
        now: Callable[[], datetime],
        busy_pauses: Sequence[float] = BUSY_PAUSES,
    ) -> None:
        self._http = http
        self._now = now
        self._busy_pauses = busy_pauses
        self._quiet_until = 0.0  # on the event loop's clock
        self._instruments: dict[str, InstrumentRules] = {}

    # --- MarketDataReader ------------------------------------------------------------------
    async def closed_candles(self, symbol: str, *, limit: int) -> list[Candle]:
        # One more than asked: the newest is usually the candle still forming.
        got = await self._kline(symbol, CandleInterval.M15, {"limit": str(limit + 1)})
        closed = [c for c in got.candles if is_closed(c, CandleInterval.M15.length, got.as_of)]
        return closed[-limit:]

    async def last_price(self, symbol: str) -> Decimal:
        return (await self.quote(symbol)).price

    async def quote(self, symbol: str) -> Quote:
        answer = await self._read(TICKERS, {"symbol": symbol})
        with _parsing(TICKERS):
            price = Decimal(answer.rows[0]["lastPrice"])
        return Quote(price=price, at=answer.server_time)

    async def instrument(self, symbol: str) -> InstrumentRules:
        if symbol not in self._instruments:
            answer = await self._read(INSTRUMENTS, {"symbol": symbol})
            if not answer.rows:
                msg = f"no instrument {symbol}"
                raise ExchangeRejected(msg)
            with _parsing(INSTRUMENTS):
                self._instruments[symbol] = parse_instrument(symbol, answer.rows[0])
        return self._instruments[symbol]

    # --- CandleReader ----------------------------------------------------------------------
    async def candles_since(self, symbol: str, *, since: datetime) -> list[Candle]:
        expected = _next_minute(since)
        found: list[Candle] = []
        while expected + MINUTE + CLOSE_GRACE <= self._now():
            page, as_of = await self._closed_page(symbol, expected)
            for candle in page:
                if candle.open_at != expected:
                    raise _missing(symbol, expected)
                expected += MINUTE
            found += page
            # WATCH: trang cuối thiếu nến mới nhất cũng là thiếu: không được coi như "chưa đóng".
            if len(page) < MAX_CANDLES:
                if expected + MINUTE + CLOSE_GRACE <= as_of:
                    raise _missing(symbol, expected)
                break
        return found

    async def recent_candles(
        self, symbol: str, interval: CandleInterval, *, limit: int
    ) -> list[Candle]:
        return (await self._kline(symbol, interval, {"limit": str(limit)})).candles

    # --- internals -------------------------------------------------------------------------
    async def _closed_page(self, symbol: str, start: datetime) -> tuple[list[Candle], datetime]:
        """Closed minutes from `start` on, at most `MAX_CANDLES` of them."""
        # Bybit answers the NEWEST rows of a window, so the window is exactly one page wide.
        params = {
            "start": str(to_ms(start)),
            "end": str(to_ms(start + (MAX_CANDLES - 1) * MINUTE)),
            "limit": str(MAX_CANDLES),
        }
        got = await self._kline(symbol, CandleInterval.M1, params)
        settled = got.as_of - CLOSE_GRACE
        return [c for c in got.candles if is_closed(c, MINUTE, settled)], got.as_of

    async def _kline(self, symbol: str, interval: CandleInterval, window: Params) -> _Kline:
        params = {"symbol": symbol, "interval": interval.value, **window}
        answer = await self._read(KLINE, params)
        # WATCH: đồng hồ máy chạy nhanh hơn sàn vài giây thì nến đang chạy trông như đã đóng. Lấy
        # giờ sớm hơn trong hai đồng hồ.
        now = self._now()
        as_of = now if answer.server_time is None else min(now, answer.server_time)
        with _parsing(KLINE):
            candles = [candle_from_row(symbol, row) for row in answer.rows]
        return _Kline(candles=sorted(candles, key=lambda c: c.open_at), as_of=as_of)

    async def _read(self, path: str, params: Params) -> _Answer:
        for pause in self._busy_pauses:
            try:
                return await self._ask(path, params)
            except ExchangeUnavailable as err:
                if not is_rate_limited(err):
                    raise
                log.warning("price_source_busy", path=path, code=err.code, pause_seconds=pause)
                # WATCH: khoảng lặng dùng CHUNG cho mọi request của process: request khác cứ gửi
                # tiếp trong lúc này thì sàn càng đếm thêm.
                self._quiet_until = max(self._quiet_until, _loop_time() + pause)
        return await self._ask(path, params)

    async def _ask(self, path: str, params: Params) -> _Answer:
        await asyncio.sleep(max(0.0, self._quiet_until - _loop_time()))
        # WATCH: span viết tay, không dùng instrumentation của httpx: nó ghi cả query và gửi
        # `traceparent` ra sàn. `record_exception` tắt vì traceback kéo theo lỗi gốc của httpx.
        with tracer.start_as_current_span(
            f"bybit GET {path}",
            kind=trace.SpanKind.CLIENT,
            attributes={"http.request.method": "GET", "url.path": path},
            record_exception=False,
            set_status_on_exception=False,
        ) as span:
            try:
                return await self._get(path, params, span)
            except ExchangeError as err:
                span.set_status(Status(StatusCode.ERROR, f"{type(err).__name__}: {err}"))
                raise

    async def _get(self, path: str, params: Params, span: Span) -> _Answer:
        try:
            response = await self._http.get(path, params={"category": CATEGORY, **params})
        except httpx.HTTPError as err:
            msg = f"GET {path}: {type(err).__name__}"
            raise ExchangeUnavailable(msg) from err
        status = response.status_code
        span.set_attribute("http.response.status_code", status)
        if not response.is_success:
            msg = f"GET {path}: HTTP {status}"
            raise ExchangeUnavailable(msg, code=str(status))
        with _parsing(path):
            # WATCH: số JSON có phần thập phân thành Decimal, không bao giờ qua float.
            body = response.json(parse_float=Decimal)
            code = int(body["retCode"])
            span.set_attribute("bybit.ret_code", code)
            if code != 0:
                msg = f"GET {path}: bybit {code}: {body.get('retMsg')}"
                raise ExchangeUnavailable(msg, code=str(code))
            stamp = body.get("time")
            return _Answer(
                rows=list(body["result"]["list"]),
                server_time=None if stamp is None else from_ms(stamp),
            )


def _loop_time() -> float:
    return asyncio.get_running_loop().time()


@contextmanager
def _parsing(path: str) -> Iterator[None]:
    """Turns what a malformed body raises into `ExchangeUnavailable`."""
    try:
        yield
    except _MALFORMED as err:
        msg = f"GET {path}: unexpected answer"
        raise ExchangeUnavailable(msg) from err


def _next_minute(moment: datetime) -> datetime:
    floor = moment.replace(second=0, microsecond=0)
    return floor if floor == moment else floor + MINUTE


def _missing(symbol: str, open_at: datetime) -> ExchangeUnavailable:
    return ExchangeUnavailable(f"{symbol}: the 1m candle of {open_at.isoformat()} is missing")
