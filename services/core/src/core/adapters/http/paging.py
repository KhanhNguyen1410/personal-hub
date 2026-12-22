"""The opaque `cursor` of list endpoints: base64 of `<created_at ISO>|<uuid>`.

# LEARN: copy từ `learning` (quyết định P3 #15: phần DB/HTTP chung chưa rút tới P4).
"""

import base64
import binascii
import uuid
from datetime import datetime
from typing import Annotated, Final

from fastapi import Query

from core.domain.errors import InvalidCursor

DEFAULT_LIMIT: Final = 20
MAX_LIMIT: Final = 100
LimitQuery = Annotated[int, Query(ge=1, le=MAX_LIMIT)]
SEPARATOR: Final = "|"


def encode_cursor(created_at: datetime, row_id: uuid.UUID) -> str:
    raw = f"{created_at.isoformat()}{SEPARATOR}{row_id}".encode()
    return base64.urlsafe_b64encode(raw).decode().rstrip("=")


def decode_cursor(raw: str) -> tuple[datetime, uuid.UUID]:
    """Raises:
    InvalidCursor: for anything that is not a cursor this service made.
    """
    try:
        padded = raw + "=" * (-len(raw) % 4)
        text = base64.b64decode(padded, altchars=b"-_", validate=True).decode()
        key_text, separator, id_text = text.partition(SEPARATOR)
        created_at = datetime.fromisoformat(key_text)
        row_id = uuid.UUID(id_text)
    except (binascii.Error, ValueError) as err:  # UnicodeDecodeError is a ValueError
        message = "invalid cursor"
        raise InvalidCursor(message) from err
    # WATCH: uuid.UUID nhận cả "{...}"; chỉ nhận dạng chuẩn ta sinh ra, và thời điểm có múi giờ.
    if not separator or str(row_id) != id_text or created_at.tzinfo is None:
        message = "invalid cursor"
        raise InvalidCursor(message)
    return created_at, row_id
