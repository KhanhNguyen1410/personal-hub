"""The login use case."""

import hashlib
import uuid
from datetime import timedelta

import pytest
from core_fakes import (
    DUMMY_HASH,
    NOW,
    FakeAudit,
    FakeRefreshTokens,
    FakeUsers,
    PasswordsSpy,
)

from core.application.login import Login
from core.domain.errors import InvalidCredentials
from core.domain.users import User

IP = "10.0.0.1"


async def test_login_issues_tokens_for_valid_password(login: Login) -> None:
    result = await login("khanh", "right-password", ip=IP)

    assert result.access.token == "access-for-khanh"
    assert result.access.expires_in == 900
    assert len(result.refresh_token) >= 43  # token_urlsafe(32) is 43 characters


async def test_unknown_user_and_wrong_password_raise_the_same_error(
    login: Login, passwords_spy: PasswordsSpy
) -> None:
    messages = []
    for username, password in [("nobody", "x"), ("khanh", "wrong")]:
        with pytest.raises(InvalidCredentials) as err:
            await login(username, password, ip=IP)
        messages.append(str(err.value))

    assert messages == ["Invalid username or password"] * 2
    assert passwords_spy.verify_calls == 2  # both branches pay for argon2


async def test_unknown_user_is_verified_against_the_dummy_hash(
    login: Login, passwords_spy: PasswordsSpy
) -> None:
    with pytest.raises(InvalidCredentials):
        await login("nobody", "x", ip=IP)

    assert passwords_spy.verified_hashes == [DUMMY_HASH]


async def test_every_login_attempt_is_audited(login: Login, audit: FakeAudit) -> None:
    await login("khanh", "right-password", ip=IP)
    with pytest.raises(InvalidCredentials):
        await login("nobody", "x", ip="10.0.0.2")

    assert [(e.action, e.actor, e.ip) for e in audit.entries] == [
        ("login_succeeded", "khanh", IP),
        ("login_failed", "nobody", "10.0.0.2"),
    ]


async def test_audit_never_contains_the_password(login: Login, audit: FakeAudit) -> None:
    with pytest.raises(InvalidCredentials):
        await login("khanh", "super-secret-guess", ip=IP)

    assert "super-secret-guess" not in repr(audit.entries)


async def test_refresh_token_is_stored_only_as_hash(
    login: Login, refresh_tokens: FakeRefreshTokens, user: User
) -> None:
    result = await login("khanh", "right-password", ip=IP)

    (record,) = refresh_tokens.added
    assert record.token_hash == hashlib.sha256(result.refresh_token.encode()).digest()
    assert record.user_id == user.id
    assert record.token_version == user.token_version
    assert record.expires_at == NOW + timedelta(days=7)
    assert isinstance(record.family_id, uuid.UUID)


async def test_each_login_starts_a_new_family(
    login: Login, refresh_tokens: FakeRefreshTokens
) -> None:
    await login("khanh", "right-password", ip=IP)
    await login("khanh", "right-password", ip=IP)

    first, second = refresh_tokens.added
    assert first.family_id != second.family_id


async def test_outdated_hash_is_upgraded_on_login(
    users: FakeUsers, login: Login, passwords_spy: PasswordsSpy, user: User
) -> None:
    passwords_spy.outdated_hashes = frozenset({user.password_hash})

    await login("khanh", "right-password", ip=IP)

    assert users.new_hashes == {user.id: "rehashed:right-password"}


async def test_current_hash_is_left_alone(users: FakeUsers, login: Login) -> None:
    await login("khanh", "right-password", ip=IP)

    assert users.new_hashes == {}
