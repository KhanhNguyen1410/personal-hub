"""`OneTimePasswords` with pyotp: 6 digits every 30 seconds (RFC 6238)."""

from datetime import datetime
from typing import Final

import pyotp
from pyotp.exceptions import OTPVerificationError

ISSUER: Final = "Personal Hub"
# LEARN: đồng hồ điện thoại lệch vài giây và người ta gõ chậm, nên nhận thêm nhịp ngay trước và ngay
# sau. Rộng hơn thì kẻ đoán mò có nhiều mã đúng hơn cùng lúc.
DRIFT_STEPS: Final = 1


class TotpCodes:
    def __init__(self, host: str) -> None:
        self._host = host

    def new_secret(self) -> str:
        return pyotp.random_base32()

    def uri(self, secret: str, username: str) -> str:
        return pyotp.TOTP(secret).provisioning_uri(f"{username}@{self._host}", issuer_name=ISSUER)

    def matching_step(self, secret: str, code: str, *, now: datetime) -> int | None:
        # WATCH: trả về nhịp chứ không trả True: người gọi phải ghi lại nhịp đã dùng, nếu không một
        # mã nhìn trộm được sẽ dùng lại được trong gần 90 giây.
        try:
            return pyotp.TOTP(secret).verify_and_get_timecode(
                code, for_time=now, valid_window=DRIFT_STEPS
            )
        except OTPVerificationError:
            return None
