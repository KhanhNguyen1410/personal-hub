"""The opaque `cursor` of the trades list."""

import base64
import binascii
import uuid
from datetime import datetime
from typing import Annotated, Final

from fastapi import Query

from trading.application.paging import Keyset
from trading.domain.errors import InvalidCursor

DEFAULT_LIMIT: Final = 50
MAX_LIMIT: Final = 100
LimitQuery = Annotated[int, Query(ge=1, le=MAX_LIMIT)]
SEPARATOR: Final = "|"


def encode_cursor(keyset: Keyset) -> str:
    raw = f"{keyset.created_at.isoformat()}{SEPARATOR}{keyset.id}".encode()
    return base64.urlsafe_b64encode(raw).decode().rstrip("=")


def decode_cursor(raw: str) -> Keyset:
    """Raises `InvalidCursor` for anything this service did not make."""
    try:
        padded = raw + "=" * (-len(raw) % 4)
        text = base64.b64decode(padded, altchars=b"-_", validate=True).decode()
        stamp, separator, id_text = text.partition(SEPARATOR)
        keyset = Keyset(created_at=datetime.fromisoformat(stamp), id=uuid.UUID(id_text))
    except (binascii.Error, ValueError) as err:  # UnicodeDecodeError is a ValueError
        message = "invalid cursor"
        raise InvalidCursor(message) from err
    if not separator or keyset.created_at.tzinfo is None:
        message = "invalid cursor"
        raise InvalidCursor(message)
    return keyset
