"""Users and refresh-token records. Plain data: no framework, no I/O."""

import uuid
from dataclasses import dataclass, field
from datetime import datetime


@dataclass(frozen=True, slots=True, kw_only=True)
class User:
    id: uuid.UUID
    username: str
    # WATCH: repr=False để hash không lọt vào log khi ai đó in cả User.
    password_hash: str = field(repr=False)
    scopes: frozenset[str]
    # WATCH: tăng số này là cách vô hiệu hoá mọi refresh token cũ của user (logout-all, Task 8).
    token_version: int


@dataclass(frozen=True, slots=True, kw_only=True)
class RefreshRecord:
    """One refresh token as stored: only its SHA-256, never the token itself."""

    id: uuid.UUID
    family_id: uuid.UUID
    user_id: uuid.UUID
    token_hash: bytes
    token_version: int
    expires_at: datetime
    created_at: datetime
    used_at: datetime | None = None
    revoked_at: datetime | None = None
