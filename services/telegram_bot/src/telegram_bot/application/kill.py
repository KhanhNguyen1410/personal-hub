"""`/kill` from the owner: ask for confirmation, then stop trading through `trading`'s API."""

from collections.abc import Mapping
from dataclasses import dataclass
from typing import Final

import structlog

from telegram_bot.application.ports import KillResult, TradingApi
from telegram_bot.domain.errors import TradingUnavailable
from telegram_bot.domain.kill import KillNonces

log = structlog.get_logger()

PROMPT: Final = "Dừng mọi giao dịch và đóng mọi vị thế? Bấm xác nhận trong 60 giây."
EXPIRED: Final = "Hết hạn, gõ /kill lại"
UNREACHABLE: Final = "Không gọi được trading, chưa rõ đã chặn lệnh chưa. Gõ /kill lại."
OUTCOMES: Final[Mapping[KillResult, str]] = {
    KillResult.STARTED: "Đã bật kill switch: chặn lệnh mới, đã khởi động đóng vị thế. Xem Hub.",
    # WATCH: `trading` đã ghi halted; chỉ workflow đóng vị thế chưa chạy. Gọi lại là an toàn.
    KillResult.NOT_STARTED: "Đã chặn lệnh mới, đóng vị thế chưa bắt đầu — gõ /kill lại",
}


@dataclass(frozen=True, slots=True, kw_only=True)
class KillReply:
    """What to tell the owner. `final` means the pressed button is spent: rewrite its message."""

    text: str
    final: bool


@dataclass(frozen=True, slots=True, kw_only=True)
class RequestKill:
    nonces: KillNonces
    owner_chat_id: int

    def __call__(self, *, chat_id: int) -> str | None:
        """The `callback_data` of the confirmation button; None means "say nothing"."""
        if chat_id != self.owner_chat_id:
            log.warning("telegram_foreign_chat", chat_id=chat_id)
            return None
        return self.nonces.issue()


@dataclass(frozen=True, slots=True, kw_only=True)
class ConfirmKill:
    api: TradingApi
    nonces: KillNonces
    owner_chat_id: int

    async def __call__(self, *, chat_id: int, data: str) -> KillReply | None:
        """None means "ignore this update, say nothing"."""
        if chat_id != self.owner_chat_id:
            log.warning("telegram_foreign_chat", chat_id=chat_id)
            return None
        if not self.nonces.redeem(data):
            # Not final: a double tap must not overwrite the outcome of the first press.
            return KillReply(text=EXPIRED, final=False)
        try:
            result = await self.api.activate_kill_switch()
        except TradingUnavailable as err:
            log.warning("telegram_kill_failed", error=str(err))
            return KillReply(text=UNREACHABLE, final=True)
        log.info("telegram_kill_switch", result=result.value)
        return KillReply(text=OUTCOMES[result], final=True)
