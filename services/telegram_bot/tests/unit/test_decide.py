"""A button press becomes a decision in core, or a short message for the user."""

import uuid

import pytest
from bot_fakes import FakeApprovalApi

from telegram_bot.application.decide import MESSAGES, HandleDecisionCallback
from telegram_bot.application.ports import DecisionResult
from telegram_bot.domain.callbacks import Verdict, encode_callback

OWNER = 1234
APPROVAL = uuid.UUID(int=9)
APPROVE = encode_callback(APPROVAL, Verdict.APPROVE)


def handler(api: FakeApprovalApi) -> HandleDecisionCallback:
    return HandleDecisionCallback(api=api, owner_chat_id=OWNER)


async def test_owner_approval_is_sent_to_core() -> None:
    api = FakeApprovalApi()

    text = await handler(api)(chat_id=OWNER, data=APPROVE)

    assert api.calls == [(APPROVAL, Verdict.APPROVE)]
    assert text == "Đã duyệt"


async def test_reject_is_shown_as_rejected() -> None:
    text = await handler(FakeApprovalApi())(
        chat_id=OWNER, data=encode_callback(APPROVAL, Verdict.REJECT)
    )

    assert text == "Đã từ chối"


async def test_foreign_chat_is_ignored_and_core_not_called() -> None:
    api = FakeApprovalApi()

    text = await handler(api)(chat_id=999, data=APPROVE)

    assert text == ""
    assert api.calls == []


async def test_malformed_callback_is_shown_not_raised() -> None:
    api = FakeApprovalApi()

    assert await handler(api)(chat_id=OWNER, data="ap:nope:a") == "Nút không hợp lệ"
    assert api.calls == []


@pytest.mark.parametrize(
    ("result", "text"),
    [
        (DecisionResult.ALREADY_DECIDED, "Đã xử lý trước đó"),
        (DecisionResult.EXPIRED, "Yêu cầu đã hết hạn"),
        (DecisionResult.NOT_FOUND, "Không tìm thấy yêu cầu"),
    ],
)
async def test_already_decided_and_expired_are_shown(result: DecisionResult, text: str) -> None:
    assert await handler(FakeApprovalApi(result))(chat_id=OWNER, data=APPROVE) == text


async def test_core_down_shows_retry_message() -> None:
    api = FakeApprovalApi()
    api.down = True

    assert await handler(api)(chat_id=OWNER, data=APPROVE) == "Hệ thống bận, thử lại"


def test_every_result_has_a_message() -> None:
    assert set(DecisionResult) - {DecisionResult.APPLIED} <= set(MESSAGES)
