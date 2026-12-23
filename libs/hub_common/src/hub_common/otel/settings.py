"""Where a process sends its traces and serves its metrics."""

from pydantic import PositiveInt
from pydantic_settings import BaseSettings, SettingsConfigDict


class ObservabilitySettings(BaseSettings):
    """From `HUB_OBS_*`. With none of them set, nothing is exported and no port is opened.

    Attributes:
        service_name: Name in Tempo; the same as the Compose service.
        traces_endpoint: Full OTLP/HTTP URL, e.g. `http://otel-collector:4318/v1/traces`; None
            exports nothing.
        metrics_port: Port of `/metrics`; None opens none.
        temporal_metrics_port: Port of the Temporal SDK's own metrics (workers); None opens none.
    """

    model_config = SettingsConfigDict(env_prefix="HUB_OBS_", frozen=True)

    service_name: str = "unknown"
    traces_endpoint: str | None = None
    metrics_port: PositiveInt | None = None
    temporal_metrics_port: PositiveInt | None = None
