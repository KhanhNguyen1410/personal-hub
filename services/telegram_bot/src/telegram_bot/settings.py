"""Configuration of `telegram-bot`, read from `HUB_TELEGRAM_*` variables."""

from typing import Annotated

from pydantic import Field, PositiveFloat, PositiveInt, SecretStr
from pydantic_settings import BaseSettings, SettingsConfigDict


class TelegramSettings(BaseSettings):
    """Settings of the bot process.

    Attributes:
        bot_token: From BotFather. Only this service holds it (decision #2).
        chat_id: The owner's chat; every other chat is ignored.
        core_url: `core` inside the Compose network.
        trading_url: `trading` inside the Compose network (`/kill`).
        polling_timeout_seconds: Long-polling wait of one `getUpdates`.
        request_timeout_seconds: Timeout of one call to the Bot API or to core.
        api_base: Another Bot API server (tests use a fake); None is Telegram's.
        log_level: Root log level.
        readiness_timeout_seconds: How long `/health/ready` waits for its checks.
    """

    # WATCH: pydantic in `input_value=` (gồm cả bí mật đã đọc được) khi thiếu hoặc sai một biến.
    model_config = SettingsConfigDict(
        env_prefix="HUB_TELEGRAM_", frozen=True, hide_input_in_errors=True
    )

    # Compose passes an empty string when .env lacks it: refuse to start, loudly.
    bot_token: Annotated[SecretStr, Field(min_length=1)]
    chat_id: int
    core_url: str = "http://core:8000"
    trading_url: str = "http://trading:8000"
    polling_timeout_seconds: PositiveInt = 30
    request_timeout_seconds: PositiveFloat = 10
    api_base: str | None = None
    log_level: str = "INFO"
    readiness_timeout_seconds: PositiveInt = 2
