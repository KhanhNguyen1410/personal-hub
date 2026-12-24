"""Check a one-time code or a recovery code, and use it up."""

import uuid
from dataclasses import dataclass
from typing import Literal

from core.application.ports import Clock, MfaRepository, OneTimePasswords
from core.domain.mfa import MfaDevice, hash_recovery_code, is_one_time_code, normalize_code

type Factor = Literal["totp", "recovery"]


@dataclass(frozen=True, slots=True, kw_only=True)
class SecondFactor:
    devices: MfaRepository
    otp: OneTimePasswords
    clock: Clock

    async def device_of(self, user_id: uuid.UUID) -> MfaDevice | None:
        return await self.devices.active(user_id)

    async def use(self, device: MfaDevice, typed: str) -> Factor | None:
        """Which factor `typed` was, or None if it is wrong or was used before.

        WATCH: gọi hàm này là TIÊU mã. Chỉ gọi sau khi mật khẩu đã đúng, nếu không người lạ
        tiêu hộ mã của chính chủ.
        """
        code, now = normalize_code(typed), self.clock()
        if not is_one_time_code(code):
            used = await self.devices.consume_recovery(
                device.user_id, hash_recovery_code(code), now=now
            )
            return "recovery" if used else None
        step = self.otp.matching_step(device.secret, code, now=now)
        if step is None or not await self.devices.consume_step(device.id, step):
            return None
        return "totp"
