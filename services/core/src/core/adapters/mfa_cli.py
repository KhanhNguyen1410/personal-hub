"""`enroll-mfa` and `reset-mfa`: the two things only someone on the server may do.

LEARN: đăng ký thiết bị đầu tiên qua web thì ai lộ được mật khẩu trước sẽ gắn điện thoại của họ. Bắt
làm trên server nghĩa là phải có quyền vào máy chủ, một yếu tố khác hẳn mật khẩu.
"""

from collections.abc import Callable
from dataclasses import dataclass
from datetime import UTC, datetime
from typing import Final, TextIO

from sqlalchemy.ext.asyncio import AsyncEngine

from core.adapters.db.audit import SqlAuditLog
from core.adapters.db.login_attempts import SqlLoginAttempts
from core.adapters.db.mfa import SqlMfaRepository
from core.adapters.db.notifications import SqlNotificationRepository
from core.adapters.db.users import SqlUserRepository
from core.adapters.mfa_cipher import MfaCipher
from core.adapters.notify.db import DbNotifier
from core.adapters.notify.fanout import FanoutNotifier
from core.adapters.qr import print_qr
from core.adapters.totp import TotpCodes
from core.application.attempts import AttemptGate
from core.application.mfa import ConfirmDevice, ResetMfa, StartDevice
from core.domain.errors import CoreError, SetupCodeRejected
from core.domain.users import User
from core.settings import CoreSettings

CODE_TRIES: Final = 3


class MfaCliError(CoreError):
    """The command cannot go on; the message says what to do."""


@dataclass(frozen=True, slots=True, kw_only=True)
class Console:
    ask: Callable[[str], str]
    out: TextIO

    def say(self, line: str) -> None:
        # Flushed: through `docker compose exec` the output is a pipe, and the next step waits.
        print(line, file=self.out, flush=True)


def _utc_now() -> datetime:
    return datetime.now(UTC)


async def _find_user(engine: AsyncEngine, username: str) -> User:
    user = await SqlUserRepository(engine).get_by_username(username)
    if user is None:
        message = f"no user named {username}"
        raise MfaCliError(message)
    return user


async def enroll_mfa(
    engine: AsyncEngine, settings: CoreSettings, username: str, console: Console
) -> None:
    """Show the QR code, wait for a code from the phone, then print the recovery codes."""
    if settings.mfa_key is None:
        message = "HUB_CORE_MFA_KEY is not set (dev: `make setup` generates it)"
        raise MfaCliError(message)
    user = await _find_user(engine, username)
    devices = SqlMfaRepository(engine, MfaCipher(settings.mfa_key.get_secret_value()))
    if await devices.summary(user.id) is not None:
        message = "this user has a device already: change it in the Hub, or run reset-mfa first"
        raise MfaCliError(message)
    otp = TotpCodes(settings.public_host)
    audit = SqlAuditLog(engine, _utc_now)
    start = StartDevice(devices=devices, otp=otp, clock=_utc_now, audit=audit)
    setup = await start(user, proven_by=None, ip=None)
    print_qr(setup.uri, console.out)
    console.say(f"Scan it with an authenticator app, or type this key: {setup.secret}")
    confirm = ConfirmDevice(
        devices=devices,
        otp=otp,
        gate=AttemptGate(
            attempts=SqlLoginAttempts(engine),
            audit=audit,
            clock=_utc_now,
        ),
        # The bell only: the bot may be down, and the operator is reading this terminal.
        notifier=FanoutNotifier([DbNotifier(SqlNotificationRepository(engine), _utc_now)]),
    )
    try:
        codes = await _confirm(confirm, user, console)
    finally:
        # Given up, Ctrl+C or no terminal: the key was printed, and the web could still confirm it
        # for ten minutes. After a success nothing is pending.
        await devices.cancel(user.id)
    console.say("2FA is on and every session is logged out. Recovery codes, each works once:")
    for code in codes:
        console.say(f"  {code}")
    console.say("Keep them away from the phone. They are not shown again.")


async def _confirm(confirm: ConfirmDevice, user: User, console: Console) -> list[str]:
    for _ in range(CODE_TRIES):
        try:
            return await confirm(user.id, console.ask("Code shown by the app: "), ip=None)
        except SetupCodeRejected as err:
            console.say(f"{err}. Check the phone's clock and type the current code.")
    message = "wrong code, 2FA stays off: run enroll-mfa again and delete the entry in the app"
    raise MfaCliError(message)


async def reset_mfa(
    engine: AsyncEngine, settings: CoreSettings, username: str, console: Console
) -> None:
    """Remove the device and the recovery codes of a user who lost the phone."""
    user = await _find_user(engine, username)
    # No key on purpose: removing a device needs no secret, and the key may be what was lost.
    reset = ResetMfa(
        devices=SqlMfaRepository(engine, MfaCipher(None)), audit=SqlAuditLog(engine, _utc_now)
    )
    if not await reset(user.id):
        message = f"{username} has no device"
        raise MfaCliError(message)
    console.say(f"2FA of {username} is removed and every session is logged out.")
    if settings.mfa_required:
        console.say("This server requires 2FA: run enroll-mfa before the next login.")
