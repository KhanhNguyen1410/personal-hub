"""Configuration of the `core` service, read from `HUB_CORE_*` variables."""

from pathlib import Path

from pydantic import PositiveFloat, PositiveInt
from pydantic_settings import BaseSettings, SettingsConfigDict


class CoreSettings(BaseSettings):
    """Settings of one `core` process.

    Attributes:
        public_origin: Origin users reach the hub at, e.g. `https://hub.example.com`.
        issuer: Value of the `iss` claim in the tokens `core` signs.
        registry_file: `registry.yaml`; without it the registry is empty.
        keys_dir: Folder with the RS256 signing keys (`<kid>.pem`).
        internal_url: Address other services reach `core` at, inside the Compose network.
        refresh_ttl_seconds: Lifetime of a refresh token.
        log_level: Root log level.
        readiness_timeout_seconds: How long `/health/ready` waits for the database.
        telegram_url: `telegram-bot` inside the Compose network; None sends nothing to Telegram.
        notify_timeout_seconds: Timeout of one call to `telegram-bot` (login waits for it).
    """

    # JAVA≈: @ConfigurationProperties("hub.core"); field thiếu giá trị mặc định là biến bắt buộc.
    model_config = SettingsConfigDict(env_prefix="HUB_CORE_", frozen=True)

    public_origin: str
    issuer: str
    keys_dir: Path = Path("/keys")
    registry_file: Path | None = None  # None: no services besides what tests add
    internal_url: str = "http://core:8000"
    refresh_ttl_seconds: PositiveInt = 604_800  # 7 days
    log_level: str = "INFO"
    readiness_timeout_seconds: PositiveInt = 2
    telegram_url: str | None = None
    notify_timeout_seconds: PositiveFloat = 3
