"""Fan-out of notifications: DB copy for the Hub, Telegram copy through the bot."""

import json
import uuid
from collections.abc import Mapping

import httpx
import pytest
from core_fakes import FakeNotifier
from prometheus_client import REGISTRY

from core.adapters.notify.fanout import FanoutNotifier
from core.adapters.notify.telegram import TelegramNotifier
from core.application.notifications import describe
from core.domain.errors import NotifyFailed

BOT_URL = "http://telegram-bot:8000"


class BrokenNotifier:
    def __init__(self) -> None:
        self.calls = 0

    async def notify(self, event: str, *, severity: str, details: Mapping[str, object]) -> None:  # noqa: ARG002
        self.calls += 1
        message = "bot is down"
        raise NotifyFailed(message)


def failures() -> float:
    labels = {"channel": "BrokenNotifier"}
    return REGISTRY.get_sample_value("hub_notify_failures_total", labels) or 0


async def test_fanout_keeps_going_when_telegram_fails() -> None:
    broken, recorder, before = BrokenNotifier(), FakeNotifier(), failures()
    fanout = FanoutNotifier([broken, recorder])

    await fanout.notify("login_from_new_ip", severity="warning", details={})

    assert broken.calls == 1
    assert recorder.events == [("login_from_new_ip", "warning")]
    assert failures() == before + 1


def test_known_event_gets_vietnamese_title_from_the_table() -> None:
    message = describe("login_from_new_ip", details={"username": "khanh", "ip": "10.0.0.9"})

    assert message.title == "Đăng nhập từ IP mới"
    assert "10.0.0.9" in message.body


def test_missing_detail_does_not_break_the_template() -> None:
    message = describe("login_from_new_ip", details={})

    assert "?" in message.body


def test_unknown_event_uses_title_and_body_from_details() -> None:
    message = describe("morning_plan", details={"title": "Kế hoạch", "body": "2 task"})

    assert (message.title, message.body) == ("Kế hoạch", "2 task")


def test_approval_id_is_lifted_out_of_details() -> None:
    approval_id = uuid.uuid4()

    message = describe("approval_requested", details={"approval_id": str(approval_id)})

    assert message.approval_id == approval_id


def test_malformed_approval_id_is_dropped() -> None:
    assert describe("approval_requested", details={"approval_id": "nope"}).approval_id is None


def telegram(handler: httpx.MockTransport) -> TelegramNotifier:
    return TelegramNotifier(
        httpx.AsyncClient(transport=handler), BOT_URL, lambda: "core-token", timeout_seconds=3
    )


async def test_telegram_notifier_posts_text_and_approval_id_with_core_token() -> None:
    seen: list[httpx.Request] = []

    def handle(request: httpx.Request) -> httpx.Response:
        seen.append(request)
        return httpx.Response(202)

    approval_id = uuid.uuid4()
    await telegram(httpx.MockTransport(handle)).notify(
        "approval_requested",
        severity="info",
        details={"approval_id": str(approval_id), "title": "Dời 2 task"},
    )

    request = seen[0]
    assert str(request.url) == f"{BOT_URL}/v1/messages"
    assert request.headers["Authorization"] == "Bearer core-token"
    body = json.loads(request.content)
    assert body["approval_id"] == str(approval_id)
    assert "Dời 2 task" in body["text"]


@pytest.mark.parametrize("status", [403, 502])
async def test_telegram_error_status_is_notify_failed(status: int) -> None:
    notifier = telegram(httpx.MockTransport(lambda _: httpx.Response(status)))

    with pytest.raises(NotifyFailed):
        await notifier.notify("x", severity="info", details={})


async def test_telegram_unreachable_is_notify_failed() -> None:
    def refuse(request: httpx.Request) -> httpx.Response:
        raise httpx.ConnectError("refused", request=request)

    with pytest.raises(NotifyFailed):
        await telegram(httpx.MockTransport(refuse)).notify("x", severity="info", details={})
