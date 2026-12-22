"""What the use cases need from the outside world. Adapters implement these `Protocol`s.

# JAVA≈: interface của Spring; ở đây Protocol là structural typing, không cần `implements`.
"""

import uuid
from collections.abc import Callable, Mapping
from dataclasses import dataclass
from datetime import datetime
from typing import Literal, Protocol

from core.domain.approvals import Approval, ApprovalStatus, DecisionRecord, NewApproval
from core.domain.clients import ServiceClient
from core.domain.notifications import Notification
from core.domain.users import RefreshRecord, User
from hub_common.manifest import ServiceManifest

Clock = Callable[[], datetime]


@dataclass(frozen=True, slots=True, kw_only=True)
class IssuedAccessToken:
    token: str
    expires_in: int
    # The `scope` claim, echoed by the token endpoint (RFC 6749 §5.1).
    scopes: frozenset[str]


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


class LoginAttempts(Protocol):
    async def reserve(self, ip: str, *, now: datetime) -> datetime | None:
        """Atomically admit one login attempt from `ip`, counting it as a failure up front.

        Returns `blocked_until` (and counts nothing) if the address is blocked, otherwise None.
        WATCH: kiểm tra và đếm phải là một bước nguyên tử, không đọc rồi ghi.
        """
        ...

    async def clear(self, ip: str) -> None: ...


class AuditLog(Protocol):
    async def record(
        self,
        action: str,
        *,
        actor: str | None,
        ip: str | None,
        details: Mapping[str, object] | None = None,
    ) -> None: ...

    async def recent_successful_ips(self, actor: str, *, limit: int) -> list[str]: ...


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


class ServiceTokenIssuer(Protocol):
    def issue_service(self, client_id: str, scopes: frozenset[str]) -> IssuedAccessToken: ...


class ServiceClientRepository(Protocol):
    async def get(self, client_id: str) -> ServiceClient | None: ...


class ManifestFetcher(Protocol):
    async def fetch(self, url: str) -> ServiceManifest | None:
        """The service's manifest, or None for any failure (timeout, bad status, bad body)."""
        ...


class NotificationRepository(Protocol):
    async def add(self, notification: Notification) -> None: ...

    async def list_recent(
        self, *, unread_only: bool, limit: int, after: tuple[datetime, uuid.UUID] | None
    ) -> list[Notification]:
        """Newest first; `after` is the (created_at, id) of the last row of the previous page."""
        ...

    async def unread_count(self) -> int: ...

    async def mark_read(self, notification_id: uuid.UUID, *, now: datetime) -> bool:
        """Set `read_at` if unset; False only when no notification has this id."""
        ...


class ApprovalRepository(Protocol):
    async def add(self, item: NewApproval, *, now: datetime) -> tuple[Approval, bool]:
        """Store a new approval; True if created, False with the old row on a repeated key."""
        ...

    async def get(self, approval_id: uuid.UUID) -> Approval | None: ...

    async def list_recent(
        self,
        *,
        status: ApprovalStatus | None,
        limit: int,
        after: tuple[datetime, uuid.UUID] | None,
    ) -> list[Approval]: ...

    async def decide(
        self,
        approval_id: uuid.UUID,
        record: DecisionRecord,
        *,
        now: datetime,
    ) -> Approval | None:
        """Decide a pending, unexpired approval and audit it, in ONE transaction.

        WATCH: phải là một câu UPDATE ... WHERE status='pending' AND expires_at > now: hai người
        quyết định cùng lúc thì đúng một bên thắng. None = không có dòng nào đổi.
        """
        ...

    async def expire(self, approval_id: uuid.UUID, *, now: datetime) -> Approval | None:
        """Expire if pending; else the row as it is (a decision may have won). None if unknown."""
        ...


class ApprovalSignaler(Protocol):
    async def wake(self, workflow_id: str, approval_id: uuid.UUID) -> None:
        """Tell the workflow to read its approval again. Never raises: a lost wake-up is fine,
        the workflow reads the database at its deadline anyway (ADR-012)."""
        ...
