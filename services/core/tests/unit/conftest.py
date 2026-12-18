"""Fixtures that wire the fakes into the `Login` use case."""

import uuid

import pytest
from core_fakes import (
    DUMMY_HASH,
    GOOD_HASH,
    NOW,
    FakeAudit,
    FakeIssuer,
    FakeRefreshTokens,
    FakeUsers,
    PasswordsSpy,
)

from core.application.login import Login, LoginPolicy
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
def login(
    users: FakeUsers,
    refresh_tokens: FakeRefreshTokens,
    audit: FakeAudit,
    passwords_spy: PasswordsSpy,
) -> Login:
    return Login(
        users=users,
        refresh_tokens=refresh_tokens,
        audit=audit,
        passwords=passwords_spy,
        issuer=FakeIssuer(),
        clock=lambda: NOW,
        policy=LoginPolicy(refresh_ttl_seconds=604800, dummy_hash=DUMMY_HASH),
    )
