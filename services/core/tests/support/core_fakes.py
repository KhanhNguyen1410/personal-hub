"""In-memory fakes of the `core` ports, so use cases are tested without Postgres or argon2.

Lives outside `tests/unit` so unit and integration tests can import it (`pythonpath` in pyproject).
"""

import uuid
from collections.abc import Mapping
from dataclasses import dataclass, field
from datetime import UTC, datetime

from core.application.ports import IssuedAccessToken
from core.domain.users import RefreshRecord, User

NOW = datetime(2026, 12, 18, 9, 0, tzinfo=UTC)
GOOD_HASH = "hash:right-password"
DUMMY_HASH = "hash:dummy"


class FakeUsers:
    def __init__(self, *users: User) -> None:
        self.by_name = {user.username: user for user in users}
        self.new_hashes: dict[uuid.UUID, str] = {}

    async def get_by_username(self, username: str) -> User | None:
        return self.by_name.get(username)

    async def get(self, user_id: uuid.UUID) -> User | None:
        return next((u for u in self.by_name.values() if u.id == user_id), None)

    async def update_password_hash(self, user_id: uuid.UUID, password_hash: str) -> None:
        self.new_hashes[user_id] = password_hash


class FakeRefreshTokens:
    def __init__(self) -> None:
        self.added: list[RefreshRecord] = []

    async def add(self, record: RefreshRecord) -> None:
        self.added.append(record)


@dataclass
class AuditEntry:
    action: str
    actor: str | None
    ip: str | None
    details: Mapping[str, object]


class FakeAudit:
    def __init__(self) -> None:
        self.entries: list[AuditEntry] = []

    async def record(
        self,
        action: str,
        *,
        actor: str | None,
        ip: str | None,
        details: Mapping[str, object] | None = None,
    ) -> None:
        self.entries.append(AuditEntry(action, actor, ip, details or {}))


@dataclass
class PasswordsSpy:
    """Accepts only `right-password`; counts calls so tests can prove argon2 ran on every branch."""

    outdated_hashes: frozenset[str] = frozenset()
    verify_calls: int = 0
    verified_hashes: list[str] = field(default_factory=list)

    async def verify(self, password_hash: str, password: str) -> bool:
        self.verify_calls += 1
        self.verified_hashes.append(password_hash)
        return password_hash == GOOD_HASH and password == "right-password"

    def needs_rehash(self, password_hash: str) -> bool:
        return password_hash in self.outdated_hashes

    async def hash(self, password: str) -> str:
        return f"rehashed:{password}"


class FakeIssuer:
    def issue(self, user: User) -> IssuedAccessToken:
        return IssuedAccessToken(token=f"access-for-{user.username}", expires_in=900)
