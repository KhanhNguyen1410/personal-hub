"""Log a user in: check the password, open a refresh-token family, issue an access token."""

import hashlib
import secrets
import uuid
from dataclasses import dataclass
from datetime import datetime, timedelta

from core.application.attempts import AttemptGate
from core.application.ports import (
    AccessTokenIssuer,
    AuditLog,
    Clock,
    IssuedAccessToken,
    Notifier,
    PasswordVerifier,
    RefreshTokenRepository,
    UserRepository,
)
from core.application.second_factor import Factor, SecondFactor
from core.domain.errors import (
    InvalidCredentials,
    InvalidMfaCode,
    MfaEnrollmentRequired,
    MfaRequired,
)
from core.domain.users import RefreshRecord, User

REFRESH_TOKEN_BYTES = 32
KNOWN_IP_WINDOW = 20


def hash_refresh_token(token: str) -> bytes:
    """SHA-256 of a refresh token.

    LEARN: SHA-256 đủ cho refresh token vì nó là chuỗi ngẫu nhiên 256 bit (không đoán được),
    khác mật khẩu do người đặt; mật khẩu mới cần hash chậm như argon2.
    """
    return hashlib.sha256(token.encode()).digest()


def start_refresh_token(
    user: User, family_id: uuid.UUID, now: datetime, ttl_seconds: int
) -> tuple[str, RefreshRecord]:
    """A fresh refresh token and the record to store (hash only) for it."""
    token = secrets.token_urlsafe(REFRESH_TOKEN_BYTES)
    record = RefreshRecord(
        id=uuid.uuid4(),
        family_id=family_id,
        user_id=user.id,
        token_hash=hash_refresh_token(token),
        token_version=user.token_version,
        expires_at=now + timedelta(seconds=ttl_seconds),
        created_at=now,
    )
    return token, record


@dataclass(frozen=True, slots=True, kw_only=True)
class LoginPolicy:
    refresh_ttl_seconds: int
    # A valid hash of a random password: verifying against it costs the same as a real user.
    dummy_hash: str
    mfa_required: bool


@dataclass(frozen=True, slots=True, kw_only=True)
class LoginResult:
    access: IssuedAccessToken
    refresh_token: str


@dataclass(frozen=True, slots=True, kw_only=True)
class Login:
    """# JAVA≈: một @Service; các field là dependency được inject qua constructor."""

    users: UserRepository
    refresh_tokens: RefreshTokenRepository
    audit: AuditLog
    passwords: PasswordVerifier
    issuer: AccessTokenIssuer
    clock: Clock
    gate: AttemptGate
    second_factor: SecondFactor
    notifier: Notifier
    policy: LoginPolicy

    async def __call__(
        self, username: str, password: str, *, ip: str, code: str | None = None
    ) -> LoginResult:
        """Authenticate and start a session. `code` is a one-time code or a recovery code.

        Raises:
            LoginBlocked: too many failures from this address.
            InvalidCredentials: unknown user or wrong password, indistinguishable by design.
            MfaRequired: right password, `code` missing.
            InvalidMfaCode: right password, wrong or already used `code`.
            MfaEnrollmentRequired: right password, but this server wants 2FA and there is none.
        """
        await self.gate.admit(username, ip)
        user = await self._authenticate(username, password)
        if user is None:
            await self.audit.record("login_failed", actor=username, ip=ip)
            raise InvalidCredentials
        # WATCH: chỉ hỏi mã sau khi mật khẩu đúng. Hỏi trước thì người lạ biết user nào có 2FA.
        factor = await self._check_second_factor(user, code, ip)
        await self._upgrade_hash_if_outdated(user, password)
        result = await self._open_session(user)
        # WATCH: chỉ xoá bộ đếm khi đủ cả hai yếu tố; xoá lúc mới đúng mật khẩu thì kẻ đã biết mật
        # khẩu đoán mã thoải mái.
        await self.gate.clear(ip)
        await self._warn_if_new_ip(username, ip)
        details = {"factor": factor} if factor else None
        await self.audit.record("login_succeeded", actor=username, ip=ip, details=details)
        return result

    async def _check_second_factor(self, user: User, code: str | None, ip: str) -> Factor | None:
        device = await self.second_factor.device_of(user.id)
        if device is None:
            if not self.policy.mfa_required:
                return None
            await self.audit.record("login_mfa_not_enrolled", actor=user.username, ip=ip)
            raise MfaEnrollmentRequired
        if not code or not code.strip():
            await self.audit.record("login_mfa_required", actor=user.username, ip=ip)
            raise MfaRequired
        factor = await self.second_factor.use(device, code)
        if factor is None:
            await self.audit.record("login_mfa_failed", actor=user.username, ip=ip)
            # Backoff is per address, so many addresses can still guess: the owner must hear of it.
            await self.notifier.notify(
                "login_mfa_failed",
                severity="warning",
                details={"username": user.username, "ip": ip},
            )
            raise InvalidMfaCode
        return factor

    async def _warn_if_new_ip(self, username: str, ip: str) -> None:
        known = await self.audit.recent_successful_ips(username, limit=KNOWN_IP_WINDOW)
        if ip not in known:
            await self.notifier.notify(
                "login_from_new_ip", severity="warning", details={"username": username, "ip": ip}
            )

    async def _authenticate(self, username: str, password: str) -> User | None:
        user = await self.users.get_by_username(username)
        # WATCH: user không tồn tại vẫn chạy argon2 với hash giả, để thời gian trả lời không lộ
        # username nào có thật.
        target = user.password_hash if user else self.policy.dummy_hash
        matched = await self.passwords.verify(target, password)
        return user if matched else None

    async def _upgrade_hash_if_outdated(self, user: User, password: str) -> None:
        if self.passwords.needs_rehash(user.password_hash):
            await self.users.update_password_hash(user.id, await self.passwords.hash(password))

    async def _open_session(self, user: User) -> LoginResult:
        token, record = start_refresh_token(
            user, uuid.uuid4(), self.clock(), self.policy.refresh_ttl_seconds
        )
        await self.refresh_tokens.add(record)
        return LoginResult(access=self.issuer.issue(user), refresh_token=token)
