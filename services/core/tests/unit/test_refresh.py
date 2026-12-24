"""RefreshSession, Logout and LogoutAll with in-memory fakes."""

import uuid
from dataclasses import replace
from datetime import datetime, timedelta

import pytest
from core_fakes import NOW, FakeAudit, FakeMfa, FakeNotifier, FakeRefreshStore, FakeUsers

from core.application.login import hash_refresh_token
from core.application.refresh import REUSE_GRACE, LogoutAll, RefreshSession
from core.domain.errors import RefreshRejected, RefreshReused
from core.domain.users import RefreshRecord, User

IP = "10.0.0.1"


def record(user: User, token: str, *, family: uuid.UUID, **overrides: object) -> RefreshRecord:
    values: dict[str, object] = {
        "id": uuid.uuid4(),
        "family_id": family,
        "user_id": user.id,
        "token_hash": hash_refresh_token(token),
        "token_version": user.token_version,
        "expires_at": NOW + timedelta(days=1),
        "created_at": NOW,
    }
    values.update(overrides)
    return RefreshRecord(**values)  # type: ignore[arg-type]


@pytest.fixture
def store() -> FakeRefreshStore:
    return FakeRefreshStore()


@pytest.fixture
def notifier() -> FakeNotifier:
    return FakeNotifier()


@pytest.fixture
def session(  # noqa: PLR0913, PLR0917 - a fixture that wires every fake together
    users: FakeUsers,
    store: FakeRefreshStore,
    audit: FakeAudit,
    notifier: FakeNotifier,
    mfa: FakeMfa,
) -> RefreshSession:
    from core_fakes import FakeIssuer  # noqa: PLC0415

    return RefreshSession(
        users=users,
        refresh_tokens=store,
        audit=audit,
        notifier=notifier,
        issuer=FakeIssuer(),
        clock=lambda: NOW,
        refresh_ttl_seconds=604800,
        devices=mfa,
        mfa_required=False,
    )


async def test_rotation_keeps_the_family_and_extends_expiry(
    session: RefreshSession, store: FakeRefreshStore, user: User
) -> None:
    family = uuid.uuid4()
    await store.add(record(user, "t1", family=family))

    result = await session("t1", ip=IP)

    new = store.records[hash_refresh_token(result.refresh_token)]
    assert new.family_id == family
    assert new.expires_at == NOW + timedelta(days=7)
    assert store.records[hash_refresh_token("t1")].used_at == NOW


async def test_reuse_revokes_family_and_raises_critical_alert(
    session: RefreshSession, store: FakeRefreshStore, user: User, notifier: FakeNotifier
) -> None:
    family = uuid.uuid4()
    await store.add(record(user, "t1", family=family))
    await session("t1", ip=IP)

    with pytest.raises(RefreshReused):
        await session_at(session, NOW + REUSE_GRACE + timedelta(seconds=1))("t1", ip=IP)

    assert all(r.revoked_at for r in store.records.values())
    assert notifier.events == [("refresh_token_reused", "critical")]


def session_at(session: RefreshSession, when: datetime) -> RefreshSession:
    return replace(session, clock=lambda: when)


async def test_token_reused_within_grace_is_rejected_without_revoking_family(
    session: RefreshSession, store: FakeRefreshStore, user: User, notifier: FakeNotifier
) -> None:
    await store.add(record(user, "t1", family=uuid.uuid4()))
    result = await session("t1", ip=IP)

    with pytest.raises(RefreshRejected):
        await session_at(session, NOW + REUSE_GRACE)("t1", ip=IP)

    assert store.records[hash_refresh_token(result.refresh_token)].revoked_at is None
    assert notifier.events == []


async def test_token_reused_just_after_grace_revokes_family_and_alerts(
    session: RefreshSession, store: FakeRefreshStore, user: User, notifier: FakeNotifier
) -> None:
    await store.add(record(user, "t1", family=uuid.uuid4()))
    await session("t1", ip=IP)

    with pytest.raises(RefreshReused):
        await session_at(session, NOW + REUSE_GRACE + timedelta(microseconds=1))("t1", ip=IP)

    assert all(r.revoked_at for r in store.records.values())
    assert notifier.events == [("refresh_token_reused", "critical")]


async def test_unknown_token_is_rejected_without_alert(
    session: RefreshSession, notifier: FakeNotifier
) -> None:
    with pytest.raises(RefreshRejected):
        await session("nope", ip=IP)

    assert notifier.events == []


async def test_token_issued_before_logout_all_is_rejected_and_family_revoked(
    session: RefreshSession, store: FakeRefreshStore, user: User
) -> None:
    await store.add(record(user, "t1", family=uuid.uuid4(), token_version=user.token_version - 1))

    with pytest.raises(RefreshRejected):
        await session("t1", ip=IP)

    assert store.records[hash_refresh_token("t1")].revoked_at is not None


async def test_logout_all_bumps_version_and_revokes_everything(
    store: FakeRefreshStore, users: FakeUsers, audit: FakeAudit, user: User
) -> None:
    await store.add(record(user, "t1", family=uuid.uuid4()))

    await LogoutAll(users=users, refresh_tokens=store, audit=audit, clock=lambda: NOW)(user.id)

    assert users.versions[user.id] == user.token_version + 1
    assert all(r.revoked_at for r in store.records.values())
    assert [e.action for e in audit.entries] == ["logout_all"]


async def test_refresh_is_rejected_for_an_unenrolled_user_when_mfa_is_required(
    session: RefreshSession, store: FakeRefreshStore, user: User
) -> None:
    # The session was opened before 2FA became mandatory.
    await store.add(record(user, "t1", family=uuid.uuid4()))

    with pytest.raises(RefreshRejected):
        await replace(session, mfa_required=True)("t1", ip=IP)

    assert all(r.revoked_at for r in store.records.values())


async def test_refresh_works_for_an_enrolled_user_when_mfa_is_required(
    session: RefreshSession, store: FakeRefreshStore, user: User, mfa: FakeMfa
) -> None:
    mfa.enroll(user.id)
    await store.add(record(user, "t1", family=uuid.uuid4()))

    result = await replace(session, mfa_required=True)("t1", ip=IP)

    assert result.access.token
