"""What a verified token tells a service."""

from dataclasses import dataclass
from datetime import datetime
from typing import Final

ALGORITHM: Final = "RS256"
AUDIENCE: Final = "hub-api"
# WATCH: leeway cho lệch đồng hồ giữa các container; quá lớn thì token hết hạn vẫn được nhận.
LEEWAY_SECONDS: Final = 10


@dataclass(frozen=True, slots=True, kw_only=True)
class TokenClaims:
    subject: str
    scopes: frozenset[str]
    token_id: str
    issued_at: datetime
    expires_at: datetime
