"""The second factor inside the login use case."""

import uuid
from dataclasses import replace
from datetime import datetime

import pytest
from core_fakes import (
    Clock,
    FakeAttempts,
    FakeAudit,
    FakeMfa,
    FakeNotifier,
    FakeOtp,
    FakeRefreshTokens,
    assert_readable,
)

from core.application.login import Login
from core.domain.errors import (
    InvalidCredentials,
    InvalidMfaCode,
    LoginBlocked,
    MfaEnrollmentRequired,
    MfaRequired,
)
from core.domain.users import User

IP = "10.0.0.1"
RECOVERY = "ABCD-EFGH-IJKL-MNOP"


@pytest.fixture
def enrolled(mfa: FakeMfa, user: User) -> FakeMfa:
    mfa.enroll(user.id, RECOVERY)
    return mfa


@pytest.fixture
def strict(login: Login) -> Login:
    """The same login on a server that requires 2FA."""
    return replace(login, policy=replace(login.policy, mfa_required=True))


@pytest.mark.usefixtures("enrolled")
async def test_right_password_without_a_code_asks_for_it(login: Login, audit: FakeAudit) -> None:
    for code in (None, "", "  "):
        with pytest.raises(MfaRequired):
            await login("khanh", "right-password", ip=f"10.0.0.{len(audit.entries)}", code=code)

    assert {entry.action for entry in audit.entries} == {"login_mfa_required"}


@pytest.mark.usefixtures("enrolled")
@pytest.mark.parametrize("code", [None, "000000", RECOVERY])
async def test_wrong_password_never_mentions_mfa(login: Login, code: str | None) -> None:
    with pytest.raises(InvalidCredentials):
        await login("khanh", "wrong", ip=IP, code=code)


async def test_right_code_with_a_wrong_password_is_not_used_up(
    login: Login, enrolled: FakeMfa
) -> None:
    with pytest.raises(InvalidCredentials):
        await login("khanh", "wrong", ip=IP, code=RECOVERY)

    assert (await login("khanh", "right-password", ip=IP, code=RECOVERY)).access.token
    assert enrolled.last_step == {}


@pytest.mark.usefixtures("enrolled")
async def test_right_password_and_code_opens_a_session(
    login: Login, clock: Clock, audit: FakeAudit, attempts: FakeAttempts
) -> None:
    result = await login("khanh", "right-password", ip=IP, code=FakeOtp.code(clock()))

    assert result.access.token == "access-for-khanh"
    assert audit.entries[-1].details == {"factor": "totp"}
    assert IP not in attempts.states


@pytest.mark.usefixtures("enrolled")
async def test_code_may_be_typed_with_spaces(login: Login, clock: Clock) -> None:
    code = FakeOtp.code(clock())

    assert (await login("khanh", "right-password", ip=IP, code=f" {code[:3]} {code[3:]} ")).access


@pytest.mark.usefixtures("enrolled")
async def test_used_code_is_rejected(login: Login, clock: Clock) -> None:
    code = FakeOtp.code(clock())
    await login("khanh", "right-password", ip=IP, code=code)

    with pytest.raises(InvalidMfaCode):
        await login("khanh", "right-password", ip=IP, code=code)


@pytest.mark.usefixtures("enrolled")
async def test_older_code_is_rejected_after_a_newer_one(login: Login, clock: Clock) -> None:
    await login("khanh", "right-password", ip=IP, code=FakeOtp.code(clock()))

    with pytest.raises(InvalidMfaCode):
        await login("khanh", "right-password", ip=IP, code=FakeOtp.code(clock(), drift=-1))


@pytest.mark.usefixtures("enrolled")
async def test_recovery_code_works_once(login: Login, audit: FakeAudit) -> None:
    typed = RECOVERY.lower().replace("-", " ")
    assert (await login("khanh", "right-password", ip=IP, code=typed)).access.token
    assert audit.entries[-1].details == {"factor": "recovery"}

    with pytest.raises(InvalidMfaCode):
        await login("khanh", "right-password", ip=IP, code=RECOVERY)


@pytest.mark.usefixtures("enrolled")
async def test_wrong_code_counts_toward_the_ip_backoff(login: Login, audit: FakeAudit) -> None:
    for _ in range(3):
        with pytest.raises(InvalidMfaCode):
            await login("khanh", "right-password", ip=IP, code="000000")

    with pytest.raises(LoginBlocked):
        await login("khanh", "right-password", ip=IP, code="000000")
    assert [e.action for e in audit.entries] == ["login_mfa_failed"] * 3 + ["login_blocked"]


@pytest.mark.usefixtures("enrolled")
async def test_asking_for_a_code_does_not_reset_the_backoff(login: Login) -> None:
    # Whoever knows the password must not get endless guesses by leaving the code out in between.
    for _ in range(2):
        with pytest.raises(InvalidMfaCode):
            await login("khanh", "right-password", ip=IP, code="000000")
    with pytest.raises(MfaRequired):
        await login("khanh", "right-password", ip=IP)

    with pytest.raises(LoginBlocked):
        await login("khanh", "right-password", ip=IP, code="000000")


@pytest.mark.usefixtures("enrolled")
async def test_enrolled_user_is_asked_even_when_mfa_is_optional(login: Login) -> None:
    assert login.policy.mfa_required is False

    with pytest.raises(MfaRequired):
        await login("khanh", "right-password", ip=IP)


async def test_unenrolled_user_is_refused_when_mfa_is_required(
    strict: Login, audit: FakeAudit
) -> None:
    with pytest.raises(MfaEnrollmentRequired):
        await strict("khanh", "right-password", ip=IP, code="000000")

    assert audit.entries[-1].action == "login_mfa_not_enrolled"


async def test_unenrolled_user_with_a_wrong_password_learns_nothing(strict: Login) -> None:
    with pytest.raises(InvalidCredentials):
        await strict("khanh", "wrong", ip=IP)


async def test_no_session_is_stored_before_the_second_factor(
    strict: Login, mfa: FakeMfa, user: User, refresh_tokens: FakeRefreshTokens
) -> None:
    with pytest.raises(MfaEnrollmentRequired):
        await strict("khanh", "right-password", ip=IP)
    mfa.enroll(user.id)
    with pytest.raises(MfaRequired):
        await strict("khanh", "right-password", ip=IP)
    with pytest.raises(InvalidMfaCode):
        await strict("khanh", "right-password", ip="10.0.0.2", code="000000")

    assert refresh_tokens.added == []


@pytest.mark.usefixtures("enrolled")
async def test_right_password_with_a_wrong_code_warns_the_owner(
    login: Login, login_notifier: FakeNotifier
) -> None:
    # Someone else at this point means the password has leaked.
    with pytest.raises(InvalidMfaCode):
        await login("khanh", "right-password", ip=IP, code="000000")

    assert login_notifier.events == [("login_mfa_failed", "warning")]
    assert_readable(login_notifier.messages[0], "khanh", IP)


async def test_session_opened_while_the_device_changes_carries_the_old_version(
    login: Login, enrolled: FakeMfa, user: User, refresh_tokens: FakeRefreshTokens
) -> None:
    # The device changes (and bumps the version) while the code is being checked. The session must
    # carry the version read before that, so that its first refresh is refused.
    bumped = replace(user, token_version=user.token_version + 1)
    original = enrolled.consume_recovery

    async def change_device_meanwhile(
        user_id: uuid.UUID, code_hash: bytes, *, now: datetime
    ) -> bool:
        login.users.by_name["khanh"] = bumped  # type: ignore[attr-defined]
        return await original(user_id, code_hash, now=now)

    enrolled.consume_recovery = change_device_meanwhile  # type: ignore[method-assign]

    await login("khanh", "right-password", ip=IP, code=RECOVERY)

    assert refresh_tokens.added[0].token_version == user.token_version


async def test_code_is_ignored_for_a_user_without_a_device(login: Login) -> None:
    assert (await login("khanh", "right-password", ip=IP, code="000000")).access.token
