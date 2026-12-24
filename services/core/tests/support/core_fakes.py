"""In-memory fakes of the `core` ports, so use cases are tested without Postgres or argon2.

Lives outside `tests/unit` so unit and integration tests can import it (`pythonpath` in pyproject).
"""

import asyncio
import uuid
from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field, replace
from datetime import UTC, datetime, timedelta

from core.application.notifications import TEMPLATES, UNKNOWN, describe
from core.application.ports import IssuedAccessToken
from core.domain.backoff import AttemptState, active_block, next_state
from core.domain.mfa import Activation, MfaDevice, MfaSummary, hash_recovery_code
from core.domain.notifications import Message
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
    """Records `(event, severity)` of every notification, and the text the owner would read."""

    def __init__(self) -> None:
        self.events: list[tuple[str, str]] = []
        self.messages: list[Message] = []

    async def notify(
        self,
        event: str,
        *,
        severity: str,
        details: Mapping[str, object],
    ) -> None:
        self.events.append((event, severity))
        self.messages.append(describe(event, details=details))


class RecordingSignaler:
    """Records wake-ups instead of signalling Temporal."""

    def __init__(self) -> None:
        self.woken: list[tuple[str, uuid.UUID]] = []

    async def wake(self, workflow_id: str, approval_id: uuid.UUID) -> None:
        self.woken.append((workflow_id, approval_id))


class FakeOtp:
    """The valid code is the step number itself, six digits, so tests can compute it."""

    @staticmethod
    def code(now: datetime, drift: int = 0) -> str:
        return f"{(int(now.timestamp()) // 30 + drift) % 1_000_000:06d}"

    def new_secret(self) -> str:
        return f"secret-{uuid.uuid4()}"

    def uri(self, secret: str, username: str) -> str:
        return f"otpauth://totp/{username}?secret={secret}"

    def matching_step(self, secret: str, code: str, *, now: datetime) -> int | None:  # noqa: ARG002
        step = int(now.timestamp()) // 30
        return next((step + d for d in (-1, 0, 1) if self.code(now, d) == code), None)


class FakeMfa:
    """Same rules as the SQL repository: a step only moves forward, a recovery code works once."""

    def __init__(self) -> None:
        self.confirmed: dict[uuid.UUID, tuple[MfaDevice, datetime]] = {}
        self.waiting: dict[uuid.UUID, MfaDevice] = {}
        self.last_step: dict[uuid.UUID, int] = {}
        self.codes: dict[uuid.UUID, set[bytes]] = {}

    def enroll(self, user_id: uuid.UUID, *recovery_codes: str) -> None:
        device = MfaDevice(id=uuid.uuid4(), user_id=user_id, secret="s", created_at=NOW)
        self.confirmed[user_id] = (device, NOW)
        self.codes[user_id] = {hash_recovery_code(code) for code in recovery_codes}

    async def summary(self, user_id: uuid.UUID) -> MfaSummary | None:
        found = self.confirmed.get(user_id)
        if found is None:
            return None
        left = len(self.codes.get(user_id, ()))
        return MfaSummary(confirmed_at=found[1], recovery_codes_left=left)

    async def active(self, user_id: uuid.UUID) -> MfaDevice | None:
        found = self.confirmed.get(user_id)
        return found[0] if found else None

    async def pending(self, user_id: uuid.UUID) -> MfaDevice | None:
        return self.waiting.get(user_id)

    async def start(self, device: MfaDevice, *, proven_by: uuid.UUID | None) -> bool:
        current = self.confirmed.get(device.user_id)
        if (current[0].id if current else None) != proven_by:
            return False
        self.waiting[device.user_id] = device
        return True

    async def cancel(self, user_id: uuid.UUID) -> None:
        self.waiting.pop(user_id, None)

    async def activate(self, device: MfaDevice, activation: Activation) -> bool:
        if self.waiting.get(device.user_id) != device:
            return False
        del self.waiting[device.user_id]
        self.confirmed[device.user_id] = (device, activation.now)
        self.last_step[device.id] = activation.step
        self.codes[device.user_id] = set(activation.code_hashes)
        return True

    async def consume_step(self, device_id: uuid.UUID, step: int) -> bool:
        if self.last_step.get(device_id, -1) >= step:
            return False
        self.last_step[device_id] = step
        return True

    async def consume_recovery(
        self,
        user_id: uuid.UUID,
        code_hash: bytes,
        *,
        now: datetime,  # noqa: ARG002
    ) -> bool:
        if code_hash not in self.codes.get(user_id, set()):
            return False
        self.codes[user_id].remove(code_hash)
        return True

    async def replace_recovery(
        self,
        proven_by: MfaDevice,
        code_hashes: Sequence[bytes],
        *,
        now: datetime,  # noqa: ARG002
    ) -> bool:
        if await self.active(proven_by.user_id) != proven_by:
            return False
        self.codes[proven_by.user_id] = set(code_hashes)
        return True

    async def remove(self, user_id: uuid.UUID) -> bool:
        self.waiting.pop(user_id, None)
        self.codes.pop(user_id, None)
        return self.confirmed.pop(user_id, None) is not None


def assert_readable(message: Message, *facts: str) -> None:
    """The event has a template of its own (so no service can post it) and every blank is filled."""
    assert message.title not in TEMPLATES
    assert message.title in {title for title, _ in TEMPLATES.values()}
    assert UNKNOWN not in message.body
    for fact in facts:
        assert fact in message.body
