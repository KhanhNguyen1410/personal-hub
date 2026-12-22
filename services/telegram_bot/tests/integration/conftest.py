"""The bot app against a fake Bot API; lifespan runs, so polling really starts."""

from collections.abc import AsyncIterator

import pytest
from fake_bot_api import BOT_TOKEN, OWNER_CHAT, FakeBotApi, running_fake_bot_api
from httpx import ASGITransport, AsyncClient

from hub_common.auth import AuthSettings, ServiceClientSettings
from hub_common.testing.tokens import TokenFactory
from telegram_bot.bootstrap import create_app
from telegram_bot.settings import TelegramSettings

ISSUER = "https://test/api/core"


@pytest.fixture
async def fake_bot_api() -> AsyncIterator[FakeBotApi]:
    async with running_fake_bot_api() as fake:
        yield fake


@pytest.fixture
def tokens() -> TokenFactory:
    return TokenFactory(issuer=ISSUER)


@pytest.fixture
async def api(fake_bot_api: FakeBotApi, tokens: TokenFactory) -> AsyncIterator[AsyncClient]:
    settings = TelegramSettings.model_validate(
        {
            "bot_token": BOT_TOKEN,
            "chat_id": OWNER_CHAT,
            "api_base": fake_bot_api.base_url,
            "polling_timeout_seconds": 1,
        }
    )
    app = create_app(
        settings,
        auth=AuthSettings(jwks_url="http://core:8000/.well-known/jwks.json", issuer=ISSUER),
        keys=tokens.key_source(),
        service_client=ServiceClientSettings.model_validate(
            {
                "token_url": "http://core:8000/v1/auth/token",
                "client_id": "telegram-bot",
                "client_secret": "irrelevant-in-these-tests",
            }
        ),
    )
    transport = ASGITransport(app=app, raise_app_exceptions=False)
    # LEARN: ASGITransport không chạy lifespan; tự mở để polling thật sự chạy như production.
    async with (
        app.router.lifespan_context(app),
        AsyncClient(transport=transport, base_url="http://bot") as client,
    ):
        yield client
