"""Composition root: the web app (POST /v1/messages, health) and long polling in one process."""

import time
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from typing import Final

import httpx
from aiogram import Bot, Dispatcher, Router
from aiogram.client.session.aiohttp import AiohttpSession
from aiogram.client.telegram import TelegramAPIServer
from fastapi import FastAPI

from hub_common.auth import (
    AuthSettings,
    JWKSClient,
    KeySource,
    ServiceClientSettings,
    ServiceTokenAuth,
    ServiceTokenProvider,
    install_auth,
)
from hub_common.log import configure_logging
from hub_common.observe import observe_app, observe_process
from hub_common.otel import ObservabilitySettings
from hub_common.web import ProblemSpec, RequestIdMiddleware, install_problem_handlers
from hub_common.web.health import health_router
from hub_common.web.http_client import internal_client
from telegram_bot.adapters.core_api import CoreApprovalApi
from telegram_bot.adapters.http.messages import build_messages_router
from telegram_bot.adapters.telegram.bot import (
    Polling,
    build_kill_router,
    build_router,
    new_dispatcher,
)
from telegram_bot.adapters.telegram.messenger import AiogramMessenger
from telegram_bot.adapters.trading_api import TradingKillApi
from telegram_bot.application.decide import HandleDecisionCallback
from telegram_bot.application.kill import ConfirmKill, RequestKill
from telegram_bot.domain.errors import TelegramUnavailable
from telegram_bot.domain.kill import KillNonces
from telegram_bot.settings import TelegramSettings

# WATCH: phải dài hơn thời gian `trading` chờ Temporal khi khởi động kill workflow (10 s), nếu
# không bot bỏ cuộc trước khi nhận được câu trả lời 503 "đã chặn, chưa đóng".
KILL_TIMEOUT_SECONDS: Final = 15

PROBLEMS: dict[type[Exception], ProblemSpec] = {
    TelegramUnavailable: ProblemSpec(
        status=502, slug="telegram-unavailable", title="Telegram unavailable"
    ),
}


def create_app(
    settings: TelegramSettings | None = None,
    *,
    auth: AuthSettings | None = None,
    keys: KeySource | None = None,
    service_client: ServiceClientSettings | None = None,
) -> FastAPI:
    """Build the app; uvicorn calls this with `--factory`. Each argument defaults to its env.

    Args:
        settings: `HUB_TELEGRAM_*`.
        auth: `HUB_AUTH_*`: who signs the tokens core sends to `/v1/messages`.
        keys: Signing keys; a `JWKSClient` on `auth.jwks_url` when omitted.
        service_client: `HUB_SERVICE_CLIENT_*`: the bot's own client for core's approval API.
    """
    configure_logging()  # before the settings: a bad one must be one JSON line too
    settings = settings or TelegramSettings()
    auth = auth or AuthSettings()
    service_client = service_client or ServiceClientSettings()
    stop_observing = observe_process(ObservabilitySettings(), log_level=settings.log_level)
    timeout = settings.request_timeout_seconds
    http = internal_client(timeout=timeout)
    token = ServiceTokenAuth(ServiceTokenProvider(http, service_client))
    core, trading = _service_clients(settings, token)
    bot = _bot(settings)
    dispatcher = _dispatcher(core, trading, settings.chat_id)
    polling = Polling(dispatcher, bot, timeout_seconds=settings.polling_timeout_seconds)

    @asynccontextmanager
    async def lifespan(_: FastAPI) -> AsyncIterator[None]:
        polling.start()
        yield
        await polling.stop()
        await bot.session.close()
        await core.aclose()
        await trading.aclose()
        await http.aclose()
        stop_observing()

    app = FastAPI(lifespan=lifespan, title="hub telegram-bot")
    app.add_middleware(RequestIdMiddleware)
    install_problem_handlers(app, PROBLEMS)
    install_auth(app, keys=keys or JWKSClient(http, auth.jwks_url), issuer=auth.issuer)
    app.include_router(
        health_router(
            checks={"polling": polling.check}, timeout_seconds=settings.readiness_timeout_seconds
        )
    )
    messenger = AiogramMessenger(bot, settings.chat_id, timeout_seconds=int(timeout))
    app.include_router(build_messages_router(messenger))
    observe_app(app)
    return app


def _service_clients(
    settings: TelegramSettings, token: ServiceTokenAuth
) -> tuple[httpx.AsyncClient, httpx.AsyncClient]:
    """`core` and `trading`, both as `client:telegram-bot`."""
    core = internal_client(
        base_url=settings.core_url, auth=token, timeout=settings.request_timeout_seconds
    )
    trading = internal_client(
        base_url=settings.trading_url, auth=token, timeout=KILL_TIMEOUT_SECONDS
    )
    return core, trading


def _dispatcher(
    core: httpx.AsyncClient, trading: httpx.AsyncClient, owner_chat_id: int
) -> Dispatcher:
    dispatcher = new_dispatcher()
    handle = HandleDecisionCallback(api=CoreApprovalApi(core), owner_chat_id=owner_chat_id)
    dispatcher.include_router(build_router(handle, owner_chat_id))
    dispatcher.include_router(_kill_router(trading, owner_chat_id))
    return dispatcher


def _kill_router(trading: httpx.AsyncClient, owner_chat_id: int) -> Router:
    nonces = KillNonces(time.monotonic)
    return build_kill_router(
        RequestKill(nonces=nonces, owner_chat_id=owner_chat_id),
        ConfirmKill(api=TradingKillApi(trading), nonces=nonces, owner_chat_id=owner_chat_id),
    )


def _bot(settings: TelegramSettings) -> Bot:
    api = TelegramAPIServer.from_base(settings.api_base) if settings.api_base else None
    session = AiohttpSession(api=api) if api else AiohttpSession()
    return Bot(settings.bot_token.get_secret_value(), session=session)
