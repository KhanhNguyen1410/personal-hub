"""An uploaded document: its record, never its bytes."""

import mimetypes
import re
import uuid
from dataclasses import dataclass
from datetime import datetime
from typing import Final

from learning.domain.errors import InvalidText
from learning.domain.text import clean_line

NAME_MAX: Final = 255
DEFAULT_CONTENT_TYPE: Final = "application/octet-stream"
PATH_SEPARATORS: Final = re.compile(r"[/\\]")
DOT_NAMES: Final = frozenset({".", ".."})

# WATCH: `MimeTypes()` chỉ có bảng built-in; `mimetypes.guess_type` ở mức module còn đọc
# /etc/mime.types của hệ điều hành nên kết quả đổi theo máy.
_MIME_TYPES: Final = mimetypes.MimeTypes()


@dataclass(frozen=True, slots=True, kw_only=True)
class Document:
    id: uuid.UUID
    name: str
    content_type: str
    size_bytes: int
    sha256: str
    created_at: datetime


def clean_file_name(raw: str) -> str:
    """The last path segment of what the client called the file, as a safe single line.

    LEARN: tên file chỉ để hiển thị; byte nằm ở khoá `id.hex`, nên "../../etc/passwd" không bao giờ
    thành đường dẫn. Vẫn cắt phần thư mục để tên hiển thị không gây hiểu nhầm.

    Raises:
        InvalidText: empty, too long, has control characters, or is `.` or `..`.
    """
    name = clean_line(PATH_SEPARATORS.split(raw)[-1], field="name", max_length=NAME_MAX)
    if name in DOT_NAMES:
        message = "name must not be . or .."
        raise InvalidText(message)
    return name


def content_type_for(name: str) -> str:
    """Guess from the extension only. The `Content-Type` a client sends is never trusted."""
    guessed, _ = _MIME_TYPES.guess_type(name)
    return guessed or DEFAULT_CONTENT_TYPE
