"""Fixtures that wire the fakes into the `Login` use case."""

import uuid

import pytest
from core_fakes import (
    DUMMY_HASH,
    GOOD_HASH,
    Clock,
    FakeAttempts,
    FakeAudit,
    FakeIssuer,
    FakeMfa,
    FakeNotifier,
    FakeOtp,
    FakeRefreshTokens,
    FakeUsers,
    PasswordsSpy,
)

from core.application.attempts import AttemptGate
from core.application.login import Login, LoginPolicy
from core.application.second_factor import SecondFactor
from core.domain.users import User


@pytest.fixture
def user() -> User:
    return User(
        id=uuid.UUID(int=1),
        username="khanh",
        password_hash=GOOD_HASH,
        scopes=frozenset({"hub:read"}),
        token_version=0,
    )


@pytest.fixture
def users(user: User) -> FakeUsers:
    return FakeUsers(user)


@pytest.fixture
def refresh_tokens() -> FakeRefreshTokens:
    return FakeRefreshTokens()


@pytest.fixture
def audit() -> FakeAudit:
    return FakeAudit()


@pytest.fixture
def passwords_spy() -> PasswordsSpy:
    return PasswordsSpy()


@pytest.fixture
def clock() -> Clock:
    return Clock()


@pytest.fixture
def attempts() -> FakeAttempts:
    return FakeAttempts()


@pytest.fixture
def login_notifier() -> FakeNotifier:
    return FakeNotifier()


@pytest.fixture
def mfa() -> FakeMfa:
    """Nobody has a device until a test calls `mfa.enroll`."""
    return FakeMfa()


@pytest.fixture
def gate(attempts: FakeAttempts, audit: FakeAudit, clock: Clock) -> AttemptGate:
    return AttemptGate(attempts=attempts, audit=audit, clock=clock)


@pytest.fixture
def second_factor(mfa: FakeMfa, clock: Clock) -> SecondFactor:
    return SecondFactor(devices=mfa, otp=FakeOtp(), clock=clock)


@pytest.fixture
def login(  # noqa: PLR0913, PLR0917 - a fixture that wires every fake together
    users: FakeUsers,
    refresh_tokens: FakeRefreshTokens,
    audit: FakeAudit,
    passwords_spy: PasswordsSpy,
    clock: Clock,
    gate: AttemptGate,
    second_factor: SecondFactor,
    login_notifier: FakeNotifier,
) -> Login:
    return Login(
        users=users,
        refresh_tokens=refresh_tokens,
        audit=audit,
        passwords=passwords_spy,
        issuer=FakeIssuer(),
        clock=clock,
        gate=gate,
        second_factor=second_factor,
        notifier=login_notifier,
        policy=LoginPolicy(refresh_ttl_seconds=604800, dummy_hash=DUMMY_HASH, mfa_required=False),
    )
