"""Per-IP login backoff: pure rules, no I/O.

LEARN: làm chậm theo IP thay vì khoá tài khoản: khoá tài khoản cho kẻ lạ một công cụ để khoá
chính chủ ra ngoài (DoS); làm chậm theo IP chỉ cản người đoán mật khẩu.
"""

from dataclasses import dataclass
from datetime import datetime, timedelta
from typing import Final

FAILURES_BEFORE_BACKOFF: Final = 3
BASE_DELAY: Final = timedelta(seconds=1)
MAX_DELAY: Final = timedelta(minutes=15)
FAILURE_MEMORY: Final = timedelta(hours=24)


@dataclass(frozen=True, slots=True, kw_only=True)
class AttemptState:
    consecutive_failures: int
    last_failure_at: datetime
    blocked_until: datetime | None


def block_duration(consecutive_failures: int) -> timedelta:
    """How long an address is blocked after this many failures in a row."""
    if consecutive_failures < FAILURES_BEFORE_BACKOFF:
        return timedelta(0)
    exponent = consecutive_failures - FAILURES_BEFORE_BACKOFF
    # WATCH: giới hạn số mũ trước khi nhân, để 2 ** 5000 không tràn thành số khổng lồ.
    if exponent >= int(MAX_DELAY / BASE_DELAY).bit_length():
        return MAX_DELAY
    return min(BASE_DELAY * (1 << exponent), MAX_DELAY)


def next_state(previous: AttemptState | None, now: datetime) -> AttemptState:
    """The state after one more failed login at `now`."""
    forgotten = previous is None or now - previous.last_failure_at > FAILURE_MEMORY
    failures = 1 if previous is None or forgotten else previous.consecutive_failures + 1
    delay = block_duration(failures)
    return AttemptState(
        consecutive_failures=failures,
        last_failure_at=now,
        blocked_until=now + delay if delay else None,
    )


def active_block(state: AttemptState | None, now: datetime) -> datetime | None:
    """`blocked_until` while it is still in the future, otherwise None."""
    if state is None or state.blocked_until is None or state.blocked_until <= now:
        return None
    return state.blocked_until
