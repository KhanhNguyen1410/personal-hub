"""`/kill`: a confirmation button with a short-lived nonce, then one call to `trading`."""

import pytest
from bot_fakes import FakeTradingApi

from telegram_bot.application.kill import ConfirmKill, KillReply, RequestKill
from telegram_bot.application.ports import KillResult
from telegram_bot.domain.kill import KillNonces

OWNER = 1234
STRANGER = 999


class Clock:
    def __init__(self) -> None:
        self.now = 100.0

    def __call__(self) -> float:
        return self.now


class Flow:
    def __init__(self, api: FakeTradingApi | None = None) -> None:
        self.clock = Clock()
        self.api = api or FakeTradingApi()
        nonces = KillNonces(self.clock)
        self.request = RequestKill(nonces=nonces, owner_chat_id=OWNER)
        self.confirm = ConfirmKill(api=self.api, nonces=nonces, owner_chat_id=OWNER)

    def ask(self) -> str:
        data = self.request(chat_id=OWNER)
        assert data is not None
        return data


def test_kill_button_data_fits_telegram() -> None:
    data = Flow().ask()

    assert data.startswith("kill:")
    assert len(data.encode()) <= 64


async def test_confirmed_kill_calls_trading_once() -> None:
    flow = Flow()
    data = flow.ask()
    flow.clock.now += 59

    reply = await flow.confirm(chat_id=OWNER, data=data)

    assert flow.api.calls == 1
    assert reply == KillReply(
        text="Đã bật kill switch: chặn lệnh mới, đã khởi động đóng vị thế. Xem Hub.", final=True
    )


@pytest.mark.parametrize("data", ["kill:" + "0" * 32, "kill:nope", "kill:"])
async def test_unknown_kill_nonce_does_not_call_trading(data: str) -> None:
    flow = Flow()

    reply = await flow.confirm(chat_id=OWNER, data=data)

    assert reply == KillReply(text="Hết hạn, gõ /kill lại", final=False)
    assert flow.api.calls == 0


async def test_expired_kill_nonce_does_not_call_trading() -> None:
    flow = Flow()
    data = flow.ask()
    flow.clock.now += 60

    reply = await flow.confirm(chat_id=OWNER, data=data)

    assert reply == KillReply(text="Hết hạn, gõ /kill lại", final=False)
    assert flow.api.calls == 0


async def test_a_kill_button_works_once() -> None:
    flow = Flow()
    data = flow.ask()

    await flow.confirm(chat_id=OWNER, data=data)
    second = await flow.confirm(chat_id=OWNER, data=data)

    assert flow.api.calls == 1
    # Not final: a double tap must not overwrite the outcome of the first press.
    assert second == KillReply(text="Hết hạn, gõ /kill lại", final=False)


async def test_halted_without_workflow_says_to_kill_again() -> None:
    flow = Flow(FakeTradingApi(KillResult.NOT_STARTED))

    reply = await flow.confirm(chat_id=OWNER, data=flow.ask())

    assert reply is not None
    assert reply.text == "Đã chặn lệnh mới, đóng vị thế chưa bắt đầu — gõ /kill lại"


async def test_unreachable_trading_does_not_claim_a_halt() -> None:
    api = FakeTradingApi()
    api.down = True
    flow = Flow(api)

    reply = await flow.confirm(chat_id=OWNER, data=flow.ask())

    assert reply is not None
    assert reply.text == "Không gọi được trading, chưa rõ đã chặn lệnh chưa. Gõ /kill lại."


async def test_foreign_chat_gets_no_nonce_and_cannot_use_one() -> None:
    flow = Flow()
    data = flow.ask()

    assert flow.request(chat_id=STRANGER) is None
    assert await flow.confirm(chat_id=STRANGER, data=data) is None
    assert flow.api.calls == 0
