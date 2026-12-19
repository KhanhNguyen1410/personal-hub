"""Rules for user-written text. The one place that decides what is acceptable.

LEARN: Postgres từ chối `\\x00` và chuỗi UTF-8 không hợp lệ (surrogate) bằng lỗi driver, tức 500.
Chặn ở đây để người dùng nhận 422 rõ ràng, và để schema Pydantic chỉ cần khai báo kiểu.
"""

import unicodedata
from typing import Final

from learning.domain.errors import InvalidText

TITLE_MAX: Final = 200
DESCRIPTION_MAX: Final = 10_000

CONTROL: Final = "Cc"
SURROGATE: Final = "Cs"


def _has_category(text: str, *categories: str) -> bool:
    return any(unicodedata.category(char) in categories for char in text)


def clean_line(raw: str, *, field: str, max_length: int) -> str:
    """A single-line text: NFC, trimmed, not empty, no control characters.

    Raises:
        InvalidText: empty, too long, or contains a control character or surrogate. The message
            names the field and the limit but never repeats the content.
    """
    text = unicodedata.normalize("NFC", raw).strip()
    if not text:
        message = f"{field} must not be empty"
        raise InvalidText(message)
    if len(text) > max_length:
        message = f"{field} must be at most {max_length} characters"
        raise InvalidText(message)
    if _has_category(text, CONTROL, SURROGATE):
        message = f"{field} must not contain control characters"
        raise InvalidText(message)
    return text


def clean_markdown(raw: str, *, field: str, max_length: int) -> str:
    """Multi-line text: line breaks become LF, may be empty, no NUL or surrogate.

    Raises:
        InvalidText: too long, or contains NUL or a surrogate.
    """
    text = raw.replace("\r\n", "\n").replace("\r", "\n")
    if len(text) > max_length:
        message = f"{field} must be at most {max_length} characters"
        raise InvalidText(message)
    if "\x00" in text or _has_category(text, SURROGATE):
        message = f"{field} must not contain NUL or invalid characters"
        raise InvalidText(message)
    return text
