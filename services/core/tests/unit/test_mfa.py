"""Changing the device, new recovery codes, and the operator's reset."""

import uuid

import pytest
from core_fakes import (
    Clock,
    FakeAudit,
    FakeMfa,
    FakeNotifier,
    FakeOtp,
    FakeUsers,
    PasswordsSpy,
    assert_readable,
)

from core.application.attempts import AttemptGate
from core.application.mfa import (
    SETUP_TTL,
    ConfirmDevice,
    IssueRecoveryCodes,
    Proof,
    Reauthenticate,
    ResetMfa,
    StartDevice,
)
from core.application.second_factor import SecondFactor
from core.domain.errors import (
    LoginBlocked,
    MfaNotEnrolled,
    MfaSetupExpired,
    ReauthenticationFailed,
    SetupCodeRejected,
)
from core.domain.mfa import RECOVERY_CODE_COUNT, hash_recovery_code, new_recovery_codes
from core.domain.users import User

IP = "10.0.0.1"


@pytest.fixture
def reauthenticate(  # noqa: PLR0913, PLR0917
    users: FakeUsers,
    passwords_spy: PasswordsSpy,
    gate: AttemptGate,
    second_factor: SecondFactor,
    login_notifier: FakeNotifier,
) -> Reauthenticate:
    return Reauthenticate(
        users=users,
        passwords=passwords_spy,
        gate=gate,
        second_factor=second_factor,
        notifier=login_notifier,
    )


@pytest.fixture
def start(mfa: FakeMfa, clock: Clock, audit: FakeAudit) -> StartDevice:
    return StartDevice(devices=mfa, otp=FakeOtp(), clock=clock, audit=audit)


@pytest.fixture
def confirm(mfa: FakeMfa, gate: AttemptGate, login_notifier: FakeNotifier) -> ConfirmDevice:
    return ConfirmDevice(devices=mfa, otp=FakeOtp(), gate=gate, notifier=login_notifier)


async def test_password_and_code_together_prove_who_it_is(
    reauthenticate: Reauthenticate, mfa: FakeMfa, user: User, clock: Clock
) -> None:
    mfa.enroll(user.id)

    proof = await reauthenticate(user.id, "right-password", FakeOtp.code(clock()), ip=IP)

    assert (proof.user, proof.device) == (user, await mfa.active(user.id))


@pytest.mark.parametrize("guess", [("wrong", 0), ("right-password", 5)])
async def test_wrong_password_and_wrong_code_look_the_same(
    reauthenticate: Reauthenticate, mfa: FakeMfa, user: User, guess: tuple[str, int]
) -> None:
    mfa.enroll(user.id)
    password, drift = guess
    code = FakeOtp.code(reauthenticate.second_factor.clock(), drift)

    with pytest.raises(ReauthenticationFailed) as err:
        await reauthenticate(user.id, password, code, ip=IP)

    assert str(err.value) == "Wrong password or code"


@pytest.mark.parametrize(
    ("password", "events"),
    [("right-password", [("login_mfa_failed", "warning")]), ("wrong", [])],
)
async def test_the_owner_hears_of_a_wrong_code_after_the_right_password(  # noqa: PLR0913, PLR0917
    reauthenticate: Reauthenticate,
    mfa: FakeMfa,
    user: User,
    login_notifier: FakeNotifier,
    password: str,
    events: list[tuple[str, str]],
) -> None:
    """As at the login: the backoff is per address, so many addresses can still guess."""
    mfa.enroll(user.id)

    with pytest.raises(ReauthenticationFailed):
        await reauthenticate(user.id, password, "000000", ip=IP)

    assert login_notifier.events == events


async def test_reauthentication_shares_the_login_backoff(
    reauthenticate: Reauthenticate, mfa: FakeMfa, user: User, audit: FakeAudit
) -> None:
    # A stolen access token must not become a way to guess the password without being slowed down.
    mfa.enroll(user.id)
    for _ in range(3):
        with pytest.raises(ReauthenticationFailed):
            await reauthenticate(user.id, "wrong", "000000", ip=IP)

    with pytest.raises(LoginBlocked):
        await reauthenticate(user.id, "right-password", "000000", ip=IP)
    assert audit.entries[0].action == "reauthentication_failed"


async def test_user_without_a_device_cannot_enrol_from_the_web(
    reauthenticate: Reauthenticate, user: User
) -> None:
    with pytest.raises(MfaNotEnrolled):
        await reauthenticate(user.id, "right-password", "000000", ip=IP)


async def test_unknown_user_is_refused(reauthenticate: Reauthenticate) -> None:
    with pytest.raises(ReauthenticationFailed):
        await reauthenticate(uuid.UUID(int=9), "right-password", "000000", ip=IP)


async def test_old_device_keeps_working_until_the_new_one_is_confirmed(
    start: StartDevice, confirm: ConfirmDevice, mfa: FakeMfa, user: User
) -> None:
    mfa.enroll(user.id)
    old = await mfa.active(user.id)

    setup = await start(user, proven_by=old, ip=IP)
    assert await mfa.active(user.id) == old

    await confirm(user.id, FakeOtp.code(confirm.gate.clock()), ip=IP)
    new = await mfa.active(user.id)
    assert new is not None
    assert new.secret == setup.secret


async def test_confirming_returns_ten_codes_and_stores_only_hashes(
    start: StartDevice, confirm: ConfirmDevice, mfa: FakeMfa, user: User
) -> None:
    await start(user, proven_by=None, ip=IP)

    codes = await confirm(user.id, FakeOtp.code(confirm.gate.clock()), ip=IP)

    assert len(set(codes)) == RECOVERY_CODE_COUNT
    assert mfa.codes[user.id] == {hash_recovery_code(code) for code in codes}


async def test_code_that_confirmed_the_device_cannot_log_in(
    start: StartDevice, confirm: ConfirmDevice, reauthenticate: Reauthenticate, user: User
) -> None:
    await start(user, proven_by=None, ip=IP)
    code = FakeOtp.code(confirm.gate.clock())
    await confirm(user.id, code, ip=IP)

    with pytest.raises(ReauthenticationFailed):
        await reauthenticate(user.id, "right-password", code, ip=IP)


async def test_wrong_code_does_not_activate_the_device(
    start: StartDevice, confirm: ConfirmDevice, mfa: FakeMfa, user: User
) -> None:
    await start(user, proven_by=None, ip=IP)

    with pytest.raises(SetupCodeRejected):
        await confirm(user.id, "000000", ip=IP)

    assert await mfa.active(user.id) is None


async def test_setup_expires(
    start: StartDevice, confirm: ConfirmDevice, user: User, clock: Clock
) -> None:
    await start(user, proven_by=None, ip=IP)
    clock.advance(seconds=SETUP_TTL.total_seconds() + 1)

    with pytest.raises(MfaSetupExpired):
        await confirm(user.id, FakeOtp.code(clock()), ip=IP)


async def test_confirming_without_a_setup_is_refused(
    confirm: ConfirmDevice, user: User, clock: Clock
) -> None:
    with pytest.raises(MfaSetupExpired):
        await confirm(user.id, FakeOtp.code(clock()), ip=IP)


async def test_new_recovery_codes_replace_the_old_ones(
    mfa: FakeMfa, user: User, gate: AttemptGate, login_notifier: FakeNotifier
) -> None:
    mfa.enroll(user.id, "OLD-CODE")
    proven = await mfa.active(user.id)
    assert proven is not None
    renew = IssueRecoveryCodes(devices=mfa, gate=gate, notifier=login_notifier)

    codes = await renew(Proof(user=user, device=proven), ip=IP)

    assert mfa.codes[user.id] == {hash_recovery_code(code) for code in codes}
    assert login_notifier.events == [("recovery_codes_replaced", "warning")]
    assert_readable(login_notifier.messages[0], IP)


async def test_proof_of_a_replaced_device_renews_nothing(
    mfa: FakeMfa, user: User, gate: AttemptGate, login_notifier: FakeNotifier
) -> None:
    mfa.enroll(user.id)
    stale = await mfa.active(user.id)
    assert stale is not None
    mfa.enroll(user.id, "NEW-CODE")
    renew = IssueRecoveryCodes(devices=mfa, gate=gate, notifier=login_notifier)

    with pytest.raises(ReauthenticationFailed):
        await renew(Proof(user=user, device=stale), ip=IP)

    assert mfa.codes[user.id] == {hash_recovery_code("NEW-CODE")}


async def test_starting_a_setup_is_audited_without_the_secret(
    start: StartDevice, user: User, audit: FakeAudit
) -> None:
    setup = await start(user, proven_by=None, ip=IP)

    assert [(e.action, e.actor, e.ip) for e in audit.entries] == [
        ("mfa_setup_started", str(user.id), IP)
    ]
    assert setup.secret not in repr(audit.entries)


async def test_proof_of_a_removed_device_starts_nothing(
    start: StartDevice, mfa: FakeMfa, user: User
) -> None:
    mfa.enroll(user.id)
    stale = await mfa.active(user.id)
    await mfa.remove(user.id)

    with pytest.raises(ReauthenticationFailed):
        await start(user, proven_by=stale, ip=IP)

    assert await mfa.pending(user.id) is None


async def test_guessing_the_setup_code_is_slowed_down_and_audited(
    start: StartDevice, confirm: ConfirmDevice, user: User, audit: FakeAudit
) -> None:
    # A right guess would hand out ten recovery codes to whoever holds a stolen access token.
    await start(user, proven_by=None, ip=IP)
    for _ in range(3):
        with pytest.raises(SetupCodeRejected):
            await confirm(user.id, "000000", ip=IP)

    with pytest.raises(LoginBlocked):
        await confirm(user.id, "000000", ip=IP)
    assert audit.entries[1].action == "mfa_setup_rejected"


async def test_confirming_tells_the_owner(
    start: StartDevice, confirm: ConfirmDevice, user: User, login_notifier: FakeNotifier
) -> None:
    await start(user, proven_by=None, ip=IP)

    await confirm(user.id, FakeOtp.code(confirm.gate.clock()), ip=IP)

    assert login_notifier.events == [("mfa_device_changed", "warning")]
    assert_readable(login_notifier.messages[0], IP)


async def test_reset_removes_the_device_and_is_audited(
    mfa: FakeMfa, user: User, audit: FakeAudit
) -> None:
    mfa.enroll(user.id, "X")

    assert await ResetMfa(devices=mfa, audit=audit)(user.id) is True
    assert await ResetMfa(devices=mfa, audit=audit)(user.id) is False

    assert await mfa.active(user.id) is None
    assert [e.action for e in audit.entries] == ["mfa_reset"]


def test_recovery_codes_are_readable_and_hard_to_guess() -> None:
    code = new_recovery_codes()[0]

    # 16 base32 characters: 80 bits, so a plain SHA-256 is enough to store them.
    assert [len(part) for part in code.split("-")] == [4, 4, 4, 4]


async def test_setup_does_not_print_the_secret(start: StartDevice, user: User) -> None:
    setup = await start(user, proven_by=None, ip=IP)

    assert setup.secret not in repr(setup)
