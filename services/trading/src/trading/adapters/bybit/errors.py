"""Turns a Bybit v5 response body into data or the right `ExchangeError` (spec §4.1)."""

from typing import Any, Final

from trading.domain.errors import (
    ExchangeAuthFailed,
    ExchangeError,
    ExchangeRejected,
    ExchangeUnavailable,
)

OK_CODE: Final = 0
# 10006 / 10018: rate limit; 10000 / 10016: server timeout or error; 429: the trading service is
# overloaded ("please retry"); 10429: system-level frequency protection (the docs list it for the
# WebSocket order entry; kept here because its meaning is the same). Retrying a read is safe; an
# order that met them is still "unknown" (the adapter turns it into `OrderOutcomeUnknown`).
UNAVAILABLE_CODES: Final = frozenset({429, 10000, 10006, 10016, 10018, 10429})
# 10003 invalid key, 10004 bad signature, 10005 no permission, 10010 IP not allowed, 33004 key
# expired; 10002 timestamp outside recv_window. Retrying cannot fix any of them: a human must.
AUTH_CODES: Final = frozenset({10002, 10003, 10004, 10005, 10010, 33004})
# 110043: leverage already at that value.
LEVERAGE_UNCHANGED: Final = 110043
# 110017: a reduce-only order on a position that is already zero.
REDUCE_ONLY_NO_POSITION: Final = 110017
# 110072: this orderLinkId was used before, so an order under it may already exist.
DUPLICATE_LINK_ID: Final = 110072


def error_for(code: int, message: str) -> ExchangeError:
    if code in AUTH_CODES:
        # WATCH: retMsg của 10004 chép lại chuỗi đã ký, gồm cả API key. Không giữ nó.
        return ExchangeAuthFailed(f"bybit {code}: authentication refused", code=str(code))
    text = f"bybit {code}: {message}"
    if code in UNAVAILABLE_CODES:
        return ExchangeUnavailable(text, code=str(code))
    return ExchangeRejected(message, code=str(code))


def check_body(body: dict[str, Any]) -> dict[str, Any]:
    """The `result` object of a successful response, else the mapped error.

    Bybit answers HTTP 200 with `retCode != 0` for business errors.
    """
    code = int(body.get("retCode", -1))
    if code != OK_CODE:
        raise error_for(code, str(body.get("retMsg", "")))
    result: dict[str, Any] = body.get("result") or {}
    return result
