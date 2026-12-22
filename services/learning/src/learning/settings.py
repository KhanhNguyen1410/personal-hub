"""Configuration of the `learning` service, read from `HUB_LEARNING_*` variables."""

from pathlib import Path
from typing import Annotated

from pydantic import Field, PositiveFloat, PositiveInt
from pydantic_settings import BaseSettings, SettingsConfigDict


class LearningSettings(BaseSettings):
    """Settings of one `learning` process.

    Attributes:
        log_level: Root log level.
        readiness_timeout_seconds: How long `/health/ready` waits for the database.
        files_dir: Directory of uploaded files; must exist and be writable at startup.
        max_upload_bytes: Largest accepted upload (20 MiB).
        core_url: `core` inside the Compose network (worker: approvals, notifications).
        request_timeout_seconds: Timeout of one HTTP call from the worker to core.
        morning_approval_ttl_seconds: TTL of the approval of a manual morning plan
            (`make morning-plan`); the Schedule always uses 2 hours.
    """

    # JAVA≈: @ConfigurationProperties("hub.learning"); đọc từ biến môi trường tiền tố HUB_LEARNING_.
    model_config = SettingsConfigDict(env_prefix="HUB_LEARNING_", frozen=True)

    log_level: str = "INFO"
    readiness_timeout_seconds: PositiveInt = 2
    files_dir: Path = Path("/data/documents")
    max_upload_bytes: PositiveInt = 20_971_520
    core_url: str = "http://core:8000"
    request_timeout_seconds: PositiveFloat = 10
    # Bounds are core's (MIN_TTL, MAX_TTL): 30 s to one day.
    morning_approval_ttl_seconds: Annotated[int, Field(ge=30, le=86_400)] = 7200
