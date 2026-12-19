"""The opaque `cursor` of list endpoints, and the `limit` query parameter."""

import base64
import binascii
import re
import uuid
from collections.abc import Callable
from datetime import datetime
from typing import Annotated, Final

from fastapi import Query

from learning.application.paging import AnyKeyset, Keyset
from learning.domain.errors import InvalidCursor

DEFAULT_LIMIT: Final = 50
MAX_LIMIT: Final = 100
LimitQuery = Annotated[int, Query(ge=1, le=MAX_LIMIT)]

SEPARATOR: Final = "|"
BIGINT_MIN: Final = -(2**63)
BIGINT_MAX: Final = 2**63 - 1
INTEGER_PATTERN: Final = re.compile(r"-?[0-9]{1,19}")


def encode_cursor(keyset: AnyKeyset) -> str:
    key = keyset.key.isoformat() if isinstance(keyset.key, datetime) else str(keyset.key)
    raw = f"{key}{SEPARATOR}{keyset.id}".encode()
    return base64.urlsafe_b64encode(raw).decode().rstrip("=")


def parse_position(raw: str) -> int:
    # WATCH: int() nhận cả " 1" và "1_0", nên regex chặn trước; rồi kiểm vừa bigint,
    # nếu không Postgres báo lỗi (500).
    if not INTEGER_PATTERN.fullmatch(raw):
        raise ValueError(raw)
    value = int(raw)
    if not BIGINT_MIN <= value <= BIGINT_MAX:
        raise ValueError(raw)
    return value


def parse_timestamp(raw: str) -> datetime:
    value = datetime.fromisoformat(raw)
    if value.tzinfo is None:
        raise ValueError(raw)
    return value


def _split(raw: str) -> tuple[str, uuid.UUID]:
    padded = raw + "=" * (-len(raw) % 4)
    text = base64.b64decode(padded, altchars=b"-_", validate=True).decode()
    key_text, separator, id_text = text.partition(SEPARATOR)
    row_id = uuid.UUID(id_text) if separator else None
    # WATCH: uuid.UUID nhận cả "{...}" và "urn:uuid:..."; chỉ nhận dạng chuẩn ta đã sinh ra.
    if row_id is None or str(row_id) != id_text:
        raise ValueError(raw)
    return key_text, row_id


def decode_cursor[K](raw: str, parse: Callable[[str], K]) -> Keyset[K]:
    """Turn a cursor back into a keyset.

    Raises:
        InvalidCursor: for anything that is not a cursor this service made.
    """
    try:
        key_text, row_id = _split(raw)
        return Keyset(key=parse(key_text), id=row_id)
    except (binascii.Error, ValueError) as err:  # UnicodeDecodeError is a ValueError
        message = "invalid cursor"
        raise InvalidCursor(message) from err
