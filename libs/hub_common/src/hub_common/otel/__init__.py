"""Traces: what every process installs, and what each app, engine and client adds."""

from hub_common.otel.settings import ObservabilitySettings
from hub_common.otel.tracing import (
    REQUEST_ID_ATTRIBUTE,
    configure_tracing,
    instrument_app,
    instrument_client,
    instrument_engine,
    tag_request_id,
)

__all__ = [
    "REQUEST_ID_ATTRIBUTE",
    "ObservabilitySettings",
    "configure_tracing",
    "instrument_app",
    "instrument_client",
    "instrument_engine",
    "tag_request_id",
]
