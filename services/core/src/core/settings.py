"""Configuration of the `core` service, read from `HUB_CORE_*` variables."""

from pydantic import PositiveInt
from pydantic_settings import BaseSettings, SettingsConfigDict


class CoreSettings(BaseSettings):
    """Settings of one `core` process.

    Attributes:
        public_origin: Origin users reach the hub at, e.g. `https://hub.example.com`.
        issuer: Value of the `iss` claim in the tokens `core` signs.
        log_level: Root log level.
        readiness_timeout_seconds: How long `/health/ready` waits for the database.
    """

    # JAVA≈: @ConfigurationProperties("hub.core"); field thiếu giá trị mặc định là biến bắt buộc.
    model_config = SettingsConfigDict(env_prefix="HUB_CORE_", frozen=True)

    public_origin: str
    issuer: str
    log_level: str = "INFO"
    readiness_timeout_seconds: PositiveInt = 2
