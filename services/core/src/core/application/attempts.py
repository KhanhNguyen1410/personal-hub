"""The per-IP brake in front of every password or code check."""

import math
from dataclasses import dataclass

from core.application.ports import AuditLog, Clock, LoginAttempts
from core.domain.errors import LoginBlocked


@dataclass(frozen=True, slots=True, kw_only=True)
class AttemptGate:
    attempts: LoginAttempts
    audit: AuditLog
    clock: Clock

    async def admit(self, actor: str, ip: str) -> None:
        """Count one attempt from `ip` before it runs.

        Raises:
            LoginBlocked: too many failures from this address.
        """
        # LEARN: ghi trước một lần thất bại rồi mới chạy argon2; đúng thì `clear`.
        # Nếu đếm sau argon2, N request song song cùng qua cổng "chưa bị chặn" và mỗi cái được
        # đoán một mật khẩu. Không giữ khoá dòng qua argon2: mỗi request chờ sẽ chiếm một
        # connection (pool nhỏ), tự nó thành đường DoS.
        # WATCH: chạy TRƯỚC argon2, để một IP bị chặn không còn tốn CPU của ta.
        now = self.clock()
        blocked_until = await self.attempts.reserve(ip, now=now)
        if blocked_until is not None:
            await self.audit.record("login_blocked", actor=actor, ip=ip)
            raise LoginBlocked(retry_after=math.ceil((blocked_until - now).total_seconds()))

    async def clear(self, ip: str) -> None:
        """Forget the failures of `ip`: call only after every factor was right."""
        await self.attempts.clear(ip)
