"""Backoff and new-IP alerts inside the login use case."""

import asyncio

import pytest
from core_fakes import Clock, FakeAttempts, FakeAudit, FakeNotifier, PasswordsSpy

from core.application.login import Login
from core.domain.errors import InvalidCredentials, LoginBlocked

BAD_IP = "10.0.0.1"
OTHER_IP = "10.0.0.2"


async def fail(login: Login, ip: str = BAD_IP) -> None:
    with pytest.raises(InvalidCredentials):
        await login("khanh", "wrong", ip=ip)


async def test_third_failure_blocks_ip_without_locking_account(login: Login) -> None:
    for _ in range(3):
        await fail(login)

    with pytest.raises(LoginBlocked) as blocked:
        await login("khanh", "right-password", ip=BAD_IP)
    assert blocked.value.retry_after == 1

    # The account is not locked: the same user logs in from another address.
    result = await login("khanh", "right-password", ip=OTHER_IP)
    assert result.access.token


async def test_blocked_attempt_skips_password_check(
    login: Login, passwords_spy: PasswordsSpy
) -> None:
    for _ in range(3):
        await fail(login)
    calls = passwords_spy.verify_calls

    with pytest.raises(LoginBlocked):
        await login("khanh", "right-password", ip=BAD_IP)

    assert passwords_spy.verify_calls == calls  # no argon2 work for a blocked address


async def test_blocked_attempt_is_audited_and_not_counted(
    login: Login, audit: FakeAudit, attempts: FakeAttempts
) -> None:
    for _ in range(3):
        await fail(login)

    with pytest.raises(LoginBlocked):
        await login("khanh", "wrong", ip=BAD_IP)

    assert audit.entries[-1].action == "login_blocked"
    assert attempts.states[BAD_IP].consecutive_failures == 3


async def test_block_ends_after_the_delay(login: Login, clock: Clock) -> None:
    for _ in range(3):
        await fail(login)
    clock.advance(seconds=1)

    assert (await login("khanh", "right-password", ip=BAD_IP)).access.token


async def test_retry_after_rounds_up(login: Login, clock: Clock) -> None:
    for _ in range(3):
        await fail(login)
    clock.advance(milliseconds=500)
    with pytest.raises(LoginBlocked) as blocked:
        await login("khanh", "right-password", ip=BAD_IP)

    assert blocked.value.retry_after == 1  # 0.5 s left rounds up to 1


async def test_success_clears_failures(login: Login, attempts: FakeAttempts) -> None:
    await fail(login)
    await fail(login)

    await login("khanh", "right-password", ip=BAD_IP)

    assert BAD_IP not in attempts.states


async def test_failures_older_than_24h_are_forgotten(login: Login, clock: Clock) -> None:
    for _ in range(2):
        await fail(login)
    clock.advance(hours=25)

    await fail(login)  # counts as the first failure again, so no block
    assert (await login("khanh", "right-password", ip=BAD_IP)).access.token


async def test_login_from_new_ip_notifies(login: Login, login_notifier: FakeNotifier) -> None:
    await login("khanh", "right-password", ip=BAD_IP)
    assert login_notifier.events == [("login_from_new_ip", "warning")]

    await login("khanh", "right-password", ip=BAD_IP)  # known now
    await login("khanh", "right-password", ip=OTHER_IP)

    assert login_notifier.events == [("login_from_new_ip", "warning")] * 2


async def test_parallel_guesses_run_argon2_at_most_three_times(
    login: Login, passwords_spy: PasswordsSpy
) -> None:
    results = await asyncio.gather(
        *(login("khanh", "wrong", ip=BAD_IP) for _ in range(10)), return_exceptions=True
    )

    assert passwords_spy.verify_calls == 3
    assert sum(isinstance(r, LoginBlocked) for r in results) == 7
