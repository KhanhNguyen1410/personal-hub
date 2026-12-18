"""Config a service needs to verify tokens from `core`."""

from pydantic_settings import BaseSettings, SettingsConfigDict


class AuthSettings(BaseSettings):
    model_config = SettingsConfigDict(env_prefix="HUB_AUTH_")

    jwks_url: str
    issuer: str
