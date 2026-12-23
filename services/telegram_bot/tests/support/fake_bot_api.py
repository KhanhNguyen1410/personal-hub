"""A fake Telegram Bot API on a local aiohttp server, recording every call."""

import asyncio
import json
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from dataclasses import dataclass, field
from typing import Any

from aiohttp import web
from aiohttp.test_utils import TestServer

BOT_TOKEN = "123456:TEST-token"
OWNER_CHAT = 1234
# getUpdates answers empty after this pause, so polling does not spin.
POLL_PAUSE_SECONDS = 0.05
# Booleans aiogram 3.34 requires in `getMe` (BotFullInfo).
BOT_FLAGS = (
    "can_join_groups",
    "can_read_all_group_messages",
    "supports_guest_queries",
    "supports_inline_queries",
    "needs_inline_query_location",
    "can_connect_to_business",
    "has_main_web_app",
    "has_topics_enabled",
    "allows_users_to_create_topics",
    "has_topic_sidebar",
    "can_manage_bots",
    "supports_join_request_queries",
)


@dataclass
class FakeBotApi:
    calls: list[tuple[str, dict[str, Any]]] = field(default_factory=list)
    fail: set[str] = field(default_factory=set)  # methods that answer 500
    unauthorized: bool = False  # getMe answers 401: a revoked token
    base_url: str = ""
    message_sent: asyncio.Event = field(default_factory=asyncio.Event)
    updates: list[dict[str, Any]] = field(default_factory=list)  # handed out by getUpdates once

    def sent(self, method: str) -> list[dict[str, Any]]:
        return [params for name, params in self.calls if name == method]

    async def handle(self, request: web.Request) -> web.Response:
        method = request.match_info["method"]
        params = dict(await request.post())
        self.calls.append((method, params))
        if method == "sendMessage":
            self.message_sent.set()
        if method == "getMe" and self.unauthorized:
            return _error(401, "Unauthorized")
        if method in self.fail:
            return _error(500, "Internal Server Error")
        if method == "getUpdates":
            await asyncio.sleep(POLL_PAUSE_SECONDS)
            queued, self.updates = self.updates, []
            return web.json_response({"ok": True, "result": queued})
        return web.json_response({"ok": True, "result": _result(method, params)})


def _error(status: int, description: str) -> web.Response:
    body = {"ok": False, "error_code": status, "description": description}
    return web.json_response(body, status=status)


def _result(method: str, params: dict[str, Any]) -> object:
    if method == "getMe":
        flags = dict.fromkeys(BOT_FLAGS, False)
        return {"id": 1, "is_bot": True, "first_name": "hub", "username": "hub_bot", **flags}
    if method in {"sendMessage", "editMessageText"}:
        markup = params.get("reply_markup")
        message: dict[str, Any] = {
            "message_id": 7,
            "date": 1_766_000_000,
            "chat": {"id": int(params.get("chat_id", OWNER_CHAT)), "type": "private"},
            "text": params.get("text", ""),
        }
        if markup:
            message["reply_markup"] = json.loads(str(markup))
        return message
    return True


@asynccontextmanager
async def running_fake_bot_api() -> AsyncIterator[FakeBotApi]:
    fake = FakeBotApi()
    app = web.Application()
    app.router.add_post("/bot{token}/{method}", fake.handle)
    server = TestServer(app)
    await server.start_server()
    fake.base_url = str(server.make_url("")).rstrip("/")
    try:
        yield fake
    finally:
        await server.close()
