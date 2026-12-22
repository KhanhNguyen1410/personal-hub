"""In-memory fakes of the `core` ports, so use cases are tested without Postgres or argon2.

Lives outside `tests/unit` so unit and integration tests can import it (`pythonpath` in pyproject).
"""

import asyncio
import uuid
from collections.abc import Mapping
from dataclasses import dataclass, field, replace
from datetime import UTC, datetime, timedelta

from core.application.ports import IssuedAccessToken
from core.domain.backoff import AttemptState, active_block, next_state
from core.domain.users import RefreshRecord, User

NOW = datetime(2026, 12, 18, 9, 0, tzinfo=UTC)
GOOD_HASH = "hash:right-password"
DUMMY_HASH = "hash:dummy"


class FakeUsers:
    def __init__(self, *users: User) -> None:
        self.by_name = {user.username: user for user in users}
        self.new_hashes: dict[uuid.UUID, str] = {}
        self.versions: dict[uuid.UUID, int] = {}

    async def get_by_username(self, username: str) -> User | None:
        return self.by_name.get(username)

    async def get(self, user_id: uuid.UUID) -> User | None:
        return next((u for u in self.by_name.values() if u.id == user_id), None)

    async def bump_token_version(self, user_id: uuid.UUID) -> int:
        current = next(u for u in self.by_name.values() if u.id == user_id)
        self.versions[user_id] = current.token_version + 1
        return self.versions[user_id]

    async def update_password_hash(self, user_id: uuid.UUID, password_hash: str) -> None:
        self.new_hashes[user_id] = password_hash


class FakeRefreshTokens:
    """Same rules as the SQL repository: `consume` marks a live token used exactly once."""

    def __init__(self) -> None:
        self.added: list[RefreshRecord] = []
        self.records: dict[bytes, RefreshRecord] = {}

    async def add(self, record: RefreshRecord) -> None:
        self.added.append(record)
        self.records[record.token_hash] = record

    async def consume(self, token_hash: bytes, *, now: datetime) -> RefreshRecord | None:
        found = self.records.get(token_hash)
        if found is None or found.used_at or found.revoked_at or found.expires_at <= now:
            return None
        self.records[token_hash] = replace(found, used_at=now)
        return found

    async def find(self, token_hash: bytes) -> RefreshRecord | None:
        return self.records.get(token_hash)

    async def revoke_family(self, family_id: uuid.UUID, *, now: datetime) -> None:
        for key, value in self.records.items():
            if value.family_id == family_id and value.revoked_at is None:
                self.records[key] = replace(value, revoked_at=now)

    async def revoke_all_for_user(self, user_id: uuid.UUID, *, now: datetime) -> None:
        for key, value in self.records.items():
            if value.user_id == user_id and value.revoked_at is None:
                self.records[key] = replace(value, revoked_at=now)


FakeRefreshStore = FakeRefreshTokens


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

    async def recent_successful_ips(self, actor: str, *, limit: int) -> list[str]:
        wanted = [e for e in reversed(self.entries) if e.action == "login_succeeded"]
        ips = [e.ip for e in wanted if e.actor == actor]
        return [ip for ip in ips if ip][:limit]


@dataclass
class PasswordsSpy:
    """Accepts only `right-password`; counts calls so tests can prove argon2 ran on every branch."""

    outdated_hashes: frozenset[str] = frozenset()
    verify_calls: int = 0
    verified_hashes: list[str] = field(default_factory=list)

    async def verify(self, password_hash: str, password: str) -> bool:
        # Yield so parallel callers interleave; without it `gather` runs them one by one and a
        # check-then-act race would hide behind a green test.
        await asyncio.sleep(0)
        self.verify_calls += 1
        self.verified_hashes.append(password_hash)
        return password_hash == GOOD_HASH and password == "right-password"

    def needs_rehash(self, password_hash: str) -> bool:
        return password_hash in self.outdated_hashes

    async def hash(self, password: str) -> str:
        return f"rehashed:{password}"


class FakeIssuer:
    def issue(self, user: User) -> IssuedAccessToken:
        return IssuedAccessToken(
            token=f"access-for-{user.username}", expires_in=900, scopes=user.scopes
        )

    def issue_service(self, client_id: str, scopes: frozenset[str]) -> IssuedAccessToken:
        scope = " ".join(sorted(scopes))
        return IssuedAccessToken(
            token=f"service-token-for-{client_id}:{scope}", expires_in=900, scopes=scopes
        )


class FakeAttempts:
    def __init__(self) -> None:
        self.states: dict[str, AttemptState] = {}

    async def reserve(self, ip: str, *, now: datetime) -> datetime | None:
        # No await inside, so it is atomic on the event loop, like the SQL row lock.
        blocked_until = active_block(self.states.get(ip), now)
        if blocked_until is None:
            self.states[ip] = next_state(self.states.get(ip), now)
        return blocked_until

    async def clear(self, ip: str) -> None:
        self.states.pop(ip, None)


class Clock:
    """A clock tests can move."""

    def __init__(self, now: datetime = NOW) -> None:
        self.now = now

    def __call__(self) -> datetime:
        return self.now

    def advance(self, **delta: float) -> None:
        self.now += timedelta(**delta)


class FakeNotifier:
    """Records `(event, severity)` of every notification."""

    def __init__(self) -> None:
        self.events: list[tuple[str, str]] = []

    async def notify(
        self,
        event: str,
        *,
        severity: str,
        details: Mapping[str, object],  # noqa: ARG002
    ) -> None:
        self.events.append((event, severity))  # `details` is ignored on purpose


class RecordingSignaler:
    """Records wake-ups instead of signalling Temporal."""

    def __init__(self) -> None:
        self.woken: list[tuple[str, uuid.UUID]] = []

    async def wake(self, workflow_id: str, approval_id: uuid.UUID) -> None:
        self.woken.append((workflow_id, approval_id))
