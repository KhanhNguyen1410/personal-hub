"""Turns an OKX response body into data or the right `ExchangeError` (spec §4.1)."""

from typing import Any, Final

from trading.domain.errors import (
    ExchangeAuthFailed,
    ExchangeError,
    ExchangeRejected,
    ExchangeUnavailable,
)

OK_CODE: Final = "0"
# Lệnh batch: "1" = tất cả thất bại, "2" = một phần; từng phần tử có sCode riêng.
BATCH_FAILURE_CODES: Final = frozenset({"1", "2"})
# WATCH: thử lại được chỉ vì chưa có tác động nào; đặt lệnh gặp mã này vẫn là "không rõ kết quả".
UNAVAILABLE_CODES: Final = frozenset({"50001", "50004", "50011", "50013", "50026"})
AUTH_CODES: Final = frozenset(
    {"50102", "50103", "50104", "50105", "50111", "50112", "50113", "50114"}
)


def error_for(code: str, message: str) -> ExchangeError:
    text = f"okx {code}: {message}"
    if code in UNAVAILABLE_CODES:
        return ExchangeUnavailable(text, code=code)
    if code in AUTH_CODES:
        return ExchangeAuthFailed(text, code=code)
    return ExchangeRejected(message, code=code)


def check_body(body: dict[str, Any], *, lenient: bool = False) -> list[Any]:
    """The `data` rows of a successful response, else the mapped error.

    OKX answers HTTP 200 with `code != "0"` for business errors, and for order calls puts the
    reason of each element in `data[i].sCode` / `sMsg` (top-level `code` is then `1` or `2`).
    With `lenient`, a batch whose elements failed is returned as is so the caller can count.
    """
    code = str(body.get("code", ""))
    rows: list[Any] = body.get("data") or []
    if code == OK_CODE:
        return _first_failed_row(rows)
    if lenient and code in BATCH_FAILURE_CODES and rows:
        return rows
    _first_failed_row(rows)
    raise error_for(code, str(body.get("msg", "")))


def _first_failed_row(rows: list[Any]) -> list[Any]:
    """Raise for the first element whose own `sCode` failed (candle rows are lists: skipped)."""
    for row in rows:
        if not isinstance(row, dict):
            continue
        code = str(row.get("sCode", OK_CODE))
        if code != OK_CODE:
            raise error_for(code, str(row.get("sMsg", "")))
    return rows
