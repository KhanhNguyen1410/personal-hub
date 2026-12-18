"""What the use cases need from the outside world. Adapters implement these `Protocol`s.

# JAVA≈: interface của Spring; ở đây Protocol là structural typing, không cần `implements`.
"""

import uuid
from collections.abc import Callable, Mapping
from dataclasses import dataclass
from datetime import datetime
from typing import Literal, Protocol

from core.domain.users import RefreshRecord, User

Clock = Callable[[], datetime]


@dataclass(frozen=True, slots=True, kw_only=True)
class IssuedAccessToken:
    token: str
    expires_in: int


class UserRepository(Protocol):
    async def get_by_username(self, username: str) -> User | None: ...

    async def get(self, user_id: uuid.UUID) -> User | None: ...

    async def update_password_hash(self, user_id: uuid.UUID, password_hash: str) -> None: ...

    async def bump_token_version(self, user_id: uuid.UUID) -> int: ...


class RefreshTokenRepository(Protocol):
    async def add(self, record: RefreshRecord) -> None: ...

    async def consume(self, token_hash: bytes, *, now: datetime) -> RefreshRecord | None:
        """Mark a live token as used and return it; None if unknown, used, revoked or expired.

        WATCH: phải là MỘT thao tác atomic; SELECT rồi UPDATE sẽ để hai request cùng thắng.
        """
        ...

    async def find(self, token_hash: bytes) -> RefreshRecord | None: ...

    async def revoke_family(self, family_id: uuid.UUID, *, now: datetime) -> None: ...

    async def revoke_all_for_user(self, user_id: uuid.UUID, *, now: datetime) -> None: ...


class AuditLog(Protocol):
    async def record(
        self,
        action: str,
        *,
        actor: str | None,
        ip: str | None,
        details: Mapping[str, object] | None = None,
    ) -> None: ...


class PasswordVerifier(Protocol):
    # LEARN: async vì argon2 tốn CPU (~50 ms); adapter đẩy sang thread để không chặn event loop.
    async def verify(self, password_hash: str, password: str) -> bool: ...

    def needs_rehash(self, password_hash: str) -> bool: ...

    async def hash(self, password: str) -> str: ...


class Notifier(Protocol):
    async def notify(
        self,
        event: str,
        *,
        severity: Literal["info", "warning", "critical"],
        details: Mapping[str, object],
    ) -> None: ...


class AccessTokenIssuer(Protocol):
    def issue(self, user: User) -> IssuedAccessToken: ...
