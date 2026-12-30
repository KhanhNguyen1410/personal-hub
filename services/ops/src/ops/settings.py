"""Configuration of the `ops` service, read from `HUB_OPS_*` variables."""

from pathlib import Path

from pydantic import PositiveFloat, PositiveInt
from pydantic_settings import BaseSettings, SettingsConfigDict

from ops.application.components import Component


class OpsSettings(BaseSettings):
    """Settings of one `ops` process.

    Attributes:
        log_level: Root log level.
        readiness_timeout_seconds: How long `/health/ready` waits for the database.
        core_url: `core` inside the Compose network (approvals, notifications).
        request_timeout_seconds: Timeout of one HTTP call to core.
        runner_socket: Where `hub-runner` listens on the host (ADR-022).
        deploys_file: The deploy history the host writes, mounted read-only (ADR-024).
        approval_ttl_seconds: How long a restart waits for a decision.
        ask_again_seconds: How long a declined service is left alone before the next request.
        watched: The components that are checked. One that does not run here must be left out:
            `ops` would ask to restart it for ever.
    """

    model_config = SettingsConfigDict(env_prefix="HUB_OPS_", frozen=True)

    log_level: str = "INFO"
    readiness_timeout_seconds: PositiveInt = 2
    core_url: str = "http://core:8000"
    request_timeout_seconds: PositiveFloat = 10
    runner_socket: Path = Path("/run/hub-runner/runner.sock")
    deploys_file: Path = Path("/deploys/history.jsonl")
    approval_ttl_seconds: PositiveInt = 3600
    ask_again_seconds: PositiveInt = 21_600
    # WATCH: pydantic-settings đọc tuple từ env dưới dạng JSON: `["core","learning"]`, không phải
    # danh sách cách nhau bằng dấu phẩy.
    watched: tuple[Component, ...] = tuple(Component)
