"""Refresh-token lifecycle: rotate, log out one session, log out everywhere."""

import uuid
from dataclasses import dataclass
from datetime import timedelta

from core.application.login import LoginResult, hash_refresh_token, start_refresh_token
from core.application.ports import (
    AccessTokenIssuer,
    AuditLog,
    Clock,
    MfaRepository,
    Notifier,
    RefreshTokenRepository,
    UserRepository,
)
from core.domain.errors import RefreshRejected, RefreshReused

# LEARN: hai tab reload cùng lúc, hoặc trình duyệt huỷ fetch /refresh trước khi nhận Set-Cookie,
# làm token vừa xoay quay lại một cách hợp lệ. Trong khoảng này chỉ từ chối, không huỷ family.
REUSE_GRACE = timedelta(seconds=5)


@dataclass(frozen=True, slots=True, kw_only=True)
class RefreshSession:
    users: UserRepository
    refresh_tokens: RefreshTokenRepository
    audit: AuditLog
    notifier: Notifier
    issuer: AccessTokenIssuer
    clock: Clock
    refresh_ttl_seconds: int
    devices: MfaRepository
    mfa_required: bool

    async def __call__(self, refresh_token: str, *, ip: str) -> LoginResult:
        """Trade a refresh token for a new pair, in the same family.

        Raises:
            RefreshReused: a token that was already rotated came back.
            RefreshRejected: unknown, expired, revoked, issued before a logout-all, or 2FA became
                mandatory and the user has no device.
        """
        now = self.clock()
        token_hash = hash_refresh_token(refresh_token)
        record = await self.refresh_tokens.consume(token_hash, now=now)
        if record is None:
            await self._reject(token_hash, ip=ip)
            raise RefreshRejected
        user = await self.users.get(record.user_id)
        if user is None or record.token_version != user.token_version:
            # logout-all bumped the version: this token belongs to a dead session.
            await self.refresh_tokens.revoke_family(record.family_id, now=now)
            raise RefreshRejected
        if self.mfa_required and await self.devices.summary(user.id) is None:
            # WATCH: bật 2FA mà không chặn ở đây thì phiên mở từ trước sống mãi nhờ xoay token.
            await self.refresh_tokens.revoke_family(record.family_id, now=now)
            raise RefreshRejected
        token, new_record = start_refresh_token(
            user, record.family_id, now, self.refresh_ttl_seconds
        )
        await self.refresh_tokens.add(new_record)
        await self.audit.record("refresh_succeeded", actor=user.username, ip=ip)
        return LoginResult(access=self.issuer.issue(user), refresh_token=token)

    async def _reject(self, token_hash: bytes, *, ip: str) -> None:
        """Raise `RefreshReused` if the token existed and was already used; else do nothing."""
        existing = await self.refresh_tokens.find(token_hash)
        if existing is None or existing.used_at is None:
            return
        # WATCH: biên là `<=`: đúng 5 giây vẫn thuộc cửa sổ ân hạn.
        if self.clock() - existing.used_at <= REUSE_GRACE:
            return
        # WATCH: token đã đổi mà quay lại nghĩa là có hai bên cùng giữ nó (một bên là kẻ trộm):
        # huỷ cả family, người dùng thật phải đăng nhập lại.
        await self.refresh_tokens.revoke_family(existing.family_id, now=self.clock())
        await self.audit.record(
            "refresh_reused",
            actor=str(existing.user_id),
            ip=ip,
            details={"family": str(existing.family_id)},
        )
        await self.notifier.notify(
            "refresh_token_reused",
            severity="critical",
            details={"user_id": str(existing.user_id), "ip": ip},
        )
        raise RefreshReused


@dataclass(frozen=True, slots=True, kw_only=True)
class Logout:
    refresh_tokens: RefreshTokenRepository
    clock: Clock

    async def __call__(self, refresh_token: str | None) -> None:
        """End one session. Always succeeds: logging out twice is not an error."""
        if not refresh_token:
            return
        record = await self.refresh_tokens.find(hash_refresh_token(refresh_token))
        if record is not None:
            await self.refresh_tokens.revoke_family(record.family_id, now=self.clock())


@dataclass(frozen=True, slots=True, kw_only=True)
class LogoutAll:
    users: UserRepository
    refresh_tokens: RefreshTokenRepository
    audit: AuditLog
    clock: Clock

    async def __call__(self, user_id: uuid.UUID) -> None:
        """End every session of the user. Access tokens live on until they expire (spec 3.4)."""
        await self.users.bump_token_version(user_id)
        await self.refresh_tokens.revoke_all_for_user(user_id, now=self.clock())
        await self.audit.record("logout_all", actor=str(user_id), ip=None)
