"""Manage the second factor: prove who it is, change the device, renew recovery codes, reset."""

import uuid
from dataclasses import dataclass, field
from datetime import timedelta
from typing import Final

from core.application.attempts import AttemptGate
from core.application.ports import (
    AuditLog,
    Clock,
    MfaRepository,
    Notifier,
    OneTimePasswords,
    PasswordVerifier,
    UserRepository,
)
from core.application.second_factor import SecondFactor
from core.domain.errors import (
    MfaNotEnrolled,
    MfaSetupExpired,
    ReauthenticationFailed,
    SetupCodeRejected,
)
from core.domain.mfa import (
    Activation,
    MfaDevice,
    hash_recovery_code,
    new_recovery_codes,
    normalize_code,
)
from core.domain.users import User

SETUP_TTL: Final = timedelta(minutes=10)
ON_THE_SERVER: Final = "máy chủ"


@dataclass(frozen=True, slots=True, kw_only=True)
class Proof:
    """Who it is, and the device whose code proved it. A later write must check both still hold."""

    user: User
    device: MfaDevice


@dataclass(frozen=True, slots=True, kw_only=True)
class Reauthenticate:
    """Ask for password and code again before a sensitive change.

    LEARN: access token chỉ chứng minh "phiên này đã đăng nhập". Máy để quên không khoá cũng có
    token hợp lệ, nên đổi thiết bị phải hỏi lại cả hai yếu tố.
    """

    users: UserRepository
    passwords: PasswordVerifier
    gate: AttemptGate
    second_factor: SecondFactor
    notifier: Notifier

    async def __call__(self, user_id: uuid.UUID, password: str, code: str, *, ip: str) -> Proof:
        """Raises:
        LoginBlocked: too many failures from this address (shared with the login).
        ReauthenticationFailed: wrong password or wrong code, without saying which.
        MfaNotEnrolled: there is no device; the first one is enrolled on the server.
        """
        user = await self.users.get(user_id)
        if user is None:
            raise ReauthenticationFailed
        await self.gate.admit(user.username, ip)
        if not await self.passwords.verify(user.password_hash, password):
            await self._refuse(user, ip)
        device = await self.second_factor.device_of(user.id)
        if device is None:
            raise MfaNotEnrolled
        if await self.second_factor.use(device, code) is None:
            # As at the login: backoff is per address, so many addresses can still guess.
            await self.notifier.notify(
                "login_mfa_failed",
                severity="warning",
                details={"username": user.username, "ip": ip},
            )
            await self._refuse(user, ip)
        await self.gate.clear(ip)
        return Proof(user=user, device=device)

    async def _refuse(self, user: User, ip: str) -> None:
        await self.gate.audit.record("reauthentication_failed", actor=user.username, ip=ip)
        raise ReauthenticationFailed


@dataclass(frozen=True, slots=True, kw_only=True)
class DeviceSetup:
    """What the user scans or types into the app. Shown once, never logged."""

    secret: str = field(repr=False)
    uri: str = field(repr=False)


@dataclass(frozen=True, slots=True, kw_only=True)
class StartDevice:
    """Prepare a new device next to the current one, which keeps working until `ConfirmDevice`."""

    devices: MfaRepository
    otp: OneTimePasswords
    clock: Clock
    audit: AuditLog

    async def __call__(
        self, user: User, *, proven_by: MfaDevice | None, ip: str | None
    ) -> DeviceSetup:
        """`proven_by` is None only for the first device, which the command line enrols; there
        `ip` is None too.

        Raises:
            ReauthenticationFailed: the device changed since the proof.
        """
        secret = self.otp.new_secret()
        device = MfaDevice(id=uuid.uuid4(), user_id=user.id, secret=secret, created_at=self.clock())
        proof_id = proven_by.id if proven_by else None
        if not await self.devices.start(device, proven_by=proof_id):
            raise ReauthenticationFailed
        await self.audit.record("mfa_setup_started", actor=str(user.id), ip=ip)
        return DeviceSetup(secret=secret, uri=self.otp.uri(secret, user.username))


@dataclass(frozen=True, slots=True, kw_only=True)
class ConfirmDevice:
    """The new app produced a right code: switch to it and end every session."""

    devices: MfaRepository
    otp: OneTimePasswords
    gate: AttemptGate
    notifier: Notifier

    async def __call__(self, user_id: uuid.UUID, typed: str, *, ip: str | None) -> list[str]:
        """Return the new recovery codes, in clear for the only time. `ip` is None on the server.

        Raises:
            LoginBlocked: too many failures from this address (shared with the login).
            MfaSetupExpired: no setup is waiting, or it is older than `SETUP_TTL`.
            SetupCodeRejected: the code is not from the new device.
        """
        now = self.gate.clock()
        device = await self.devices.pending(user_id)
        if device is None or now - device.created_at > SETUP_TTL:
            raise MfaSetupExpired
        # WATCH: đoán trúng ở đây là được trả 10 mã khôi phục, mà chỉ cần access token. Phải bị
        # chậm dần như đăng nhập.
        if ip is not None:
            await self.gate.admit(str(user_id), ip)
        step = self.otp.matching_step(device.secret, normalize_code(typed), now=now)
        if step is None:
            await self.gate.audit.record("mfa_setup_rejected", actor=str(user_id), ip=ip)
            raise SetupCodeRejected
        codes = new_recovery_codes()
        activation = Activation(
            step=step, code_hashes=[hash_recovery_code(code) for code in codes], now=now
        )
        if not await self.devices.activate(device, activation):
            raise MfaSetupExpired  # another setup replaced or confirmed it meanwhile
        if ip is not None:
            await self.gate.clear(ip)
        await self.gate.audit.record("mfa_device_confirmed", actor=str(user_id), ip=ip)
        await self.notifier.notify(
            "mfa_device_changed", severity="warning", details={"ip": ip or ON_THE_SERVER}
        )
        return codes


@dataclass(frozen=True, slots=True, kw_only=True)
class IssueRecoveryCodes:
    devices: MfaRepository
    gate: AttemptGate
    notifier: Notifier

    async def __call__(self, proof: Proof, *, ip: str) -> list[str]:
        """Replace all recovery codes and return the new ones, in clear for the only time.

        Raises:
            ReauthenticationFailed: the device changed since the proof.
        """
        codes = new_recovery_codes()
        hashes = [hash_recovery_code(code) for code in codes]
        if not await self.devices.replace_recovery(proof.device, hashes, now=self.gate.clock()):
            raise ReauthenticationFailed
        await self.gate.audit.record("recovery_codes_replaced", actor=str(proof.user.id), ip=ip)
        await self.notifier.notify(
            "recovery_codes_replaced", severity="warning", details={"ip": ip}
        )
        return codes


@dataclass(frozen=True, slots=True, kw_only=True)
class ResetMfa:
    """For a lost phone without recovery codes. Only the server's command line calls this."""

    devices: MfaRepository
    audit: AuditLog

    async def __call__(self, user_id: uuid.UUID) -> bool:
        """Remove the device and the codes, and end every session. False if there was none."""
        removed = await self.devices.remove(user_id)
        if removed:
            await self.audit.record("mfa_reset", actor=str(user_id), ip=None)
        return removed
