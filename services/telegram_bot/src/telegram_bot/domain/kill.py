"""The `/kill` confirmation: a short-lived, single-use nonce behind `callback_data`."""

import re
import secrets
from collections.abc import Callable
from typing import Final

KILL_PREFIX: Final = "kill:"
NONCE_TTL_SECONDS: Final = 60
NONCE_BYTES: Final = 16
PATTERN: Final = re.compile(r"kill:([0-9a-f]{32})")


class KillNonces:
    """Nonces waiting for a press, in memory.

    # LEARN: để trong bộ nhớ là đủ: bot restart thì nút cũ thành "hết hạn", tức là lỗi về phía
    # không làm gì, và người dùng gõ /kill lại. JAVA≈: như một Caffeine cache có expireAfterWrite.
    """

    def __init__(self, clock: Callable[[], float]) -> None:
        """`clock` is monotonic seconds: a change of wall time must not revive a button."""
        self._clock = clock
        self._deadlines: dict[str, float] = {}

    def issue(self) -> str:
        """The `callback_data` of a new confirmation button."""
        now = self._clock()
        self._deadlines = {n: end for n, end in self._deadlines.items() if end > now}
        nonce = secrets.token_hex(NONCE_BYTES)
        self._deadlines[nonce] = now + NONCE_TTL_SECONDS
        return f"{KILL_PREFIX}{nonce}"

    def redeem(self, data: str) -> bool:
        """True once, for a button this process made less than the TTL ago."""
        match = PATTERN.fullmatch(data)
        if match is None:
            return False
        deadline = self._deadlines.pop(match.group(1), None)
        return deadline is not None and self._clock() < deadline
