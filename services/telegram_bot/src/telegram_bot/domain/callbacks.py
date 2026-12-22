"""The `callback_data` of the two approval buttons.

Telegram caps `callback_data` at 64 bytes: `ap:` + 32 hex + `:` + one letter is 38.
"""

import re
import uuid
from enum import StrEnum
from typing import Final

from telegram_bot.domain.errors import MalformedCallback

PREFIX: Final = "ap:"
PATTERN: Final = re.compile(r"ap:([0-9a-f]{32}):([ar])")


class Verdict(StrEnum):
    APPROVE = "a"
    REJECT = "r"


def encode_callback(approval_id: uuid.UUID, verdict: Verdict) -> str:
    return f"{PREFIX}{approval_id.hex}:{verdict.value}"


def decode_callback(data: str) -> tuple[uuid.UUID, Verdict]:
    """Raises:
    MalformedCallback: anything but the exact form `encode_callback` makes.
    """
    # WATCH: callback_data do client gửi lên, sửa tay được: chỉ nhận đúng dạng ta tạo ra.
    match = PATTERN.fullmatch(data)
    if match is None:
        message = "not an approval button"
        raise MalformedCallback(message)
    return uuid.UUID(hex=match.group(1)), Verdict(match.group(2))
