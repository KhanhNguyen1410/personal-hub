"""Turn a button press into a decision in `core`, and tell the user what happened."""

from collections.abc import Mapping
from dataclasses import dataclass
from typing import Final

import structlog

from telegram_bot.application.ports import ApprovalApi, DecisionResult
from telegram_bot.domain.callbacks import Verdict, decode_callback
from telegram_bot.domain.errors import CoreUnavailable, MalformedCallback

log = structlog.get_logger()

# Every text the user can see after pressing a button, in one place.
APPLIED: Final[Mapping[Verdict, str]] = {Verdict.APPROVE: "Đã duyệt", Verdict.REJECT: "Đã từ chối"}
MESSAGES: Final[Mapping[DecisionResult, str]] = {
    DecisionResult.ALREADY_DECIDED: "Đã xử lý trước đó",
    DecisionResult.EXPIRED: "Yêu cầu đã hết hạn",
    DecisionResult.NOT_FOUND: "Không tìm thấy yêu cầu",
}
MALFORMED: Final = "Nút không hợp lệ"
BUSY: Final = "Hệ thống bận, thử lại"
IGNORED: Final = ""


@dataclass(frozen=True, slots=True, kw_only=True)
class HandleDecisionCallback:
    api: ApprovalApi
    owner_chat_id: int

    async def __call__(self, *, chat_id: int, data: str) -> str:
        """The text to show; empty means "ignore this update, say nothing"."""
        if chat_id != self.owner_chat_id:
            # WATCH: chat lạ không được chạm tới core, kể cả để hỏi trạng thái.
            log.warning("telegram_foreign_chat", chat_id=chat_id)
            return IGNORED
        try:
            approval_id, verdict = decode_callback(data)
        except MalformedCallback:
            log.warning("telegram_malformed_callback")
            return MALFORMED
        try:
            result = await self.api.decide(approval_id, verdict)
        except CoreUnavailable as err:
            log.warning("telegram_core_unavailable", error=str(err))
            return BUSY
        if result is DecisionResult.APPLIED:
            return APPLIED[verdict]
        return MESSAGES[result]
