"""Where the Temporal frontend is and how long to wait for it."""

from pydantic import PositiveFloat
from pydantic_settings import BaseSettings, SettingsConfigDict


class TemporalSettings(BaseSettings):
    """Connection settings of a Temporal client, from `HUB_TEMPORAL_*` variables.

    Attributes:
        address: host:port of the frontend, `temporal:7233` inside Compose.
        namespace: Namespace every workflow of the Hub runs in.
        connect_timeout_seconds: How long `connect` waits before giving up.
    """

    model_config = SettingsConfigDict(env_prefix="HUB_TEMPORAL_", frozen=True)

    address: str
    namespace: str = "hub"
    connect_timeout_seconds: PositiveFloat = 5.0
