"""Configuration of the `learning` service, read from `HUB_LEARNING_*` variables."""

from pydantic import PositiveInt
from pydantic_settings import BaseSettings, SettingsConfigDict


class LearningSettings(BaseSettings):
    """Settings of one `learning` process.

    Attributes:
        log_level: Root log level.
        readiness_timeout_seconds: How long `/health/ready` waits for the database.
    """

    # JAVA≈: @ConfigurationProperties("hub.learning"); đọc từ biến môi trường tiền tố HUB_LEARNING_.
    model_config = SettingsConfigDict(env_prefix="HUB_LEARNING_", frozen=True)

    log_level: str = "INFO"
    readiness_timeout_seconds: PositiveInt = 2
