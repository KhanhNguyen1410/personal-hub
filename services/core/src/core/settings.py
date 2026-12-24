"""Configuration of the `core` service, read from `HUB_CORE_*` variables."""

from pathlib import Path
from typing import Self
from urllib.parse import urlparse

from pydantic import PositiveFloat, PositiveInt, SecretStr, field_validator, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

from core.adapters.mfa_cipher import decode_key


class CoreSettings(BaseSettings):
    """Settings of one `core` process.

    Attributes:
        public_origin: Origin users reach the hub at, e.g. `https://hub.example.com`.
        issuer: Value of the `iss` claim in the tokens `core` signs.
        registry_file: `registry.yaml`; without it the registry is empty.
        keys_dir: Folder with the RS256 signing keys (`<kid>.pem`).
        strict_key_permissions: Refuse to start when group or others can access a signing key.
            Off by default because dev keys are 0644; staging switches it on.
        internal_url: Address other services reach `core` at, inside the Compose network.
        refresh_ttl_seconds: Lifetime of a refresh token.
        log_level: Root log level.
        readiness_timeout_seconds: How long `/health/ready` waits for the database.
        telegram_url: `telegram-bot` inside the Compose network; None sends nothing to Telegram.
        notify_timeout_seconds: Timeout of one call to `telegram-bot` (login waits for it).
        mfa_required: Refuse a login without a second factor. On unless switched off, so a
            forgotten variable locks the hub instead of opening it.
        mfa_key: Encrypts the TOTP secrets: 32 bytes in base64url (`make setup` generates one).
    """

    # JAVA≈: @ConfigurationProperties("hub.core"); field thiếu giá trị mặc định là biến bắt buộc.
    # WATCH: thiếu hide_input_in_errors thì lỗi cấu hình in cả khoá 2FA ra log.
    model_config = SettingsConfigDict(
        env_prefix="HUB_CORE_", frozen=True, hide_input_in_errors=True
    )

    public_origin: str
    issuer: str
    keys_dir: Path = Path("/keys")
    strict_key_permissions: bool = False
    registry_file: Path | None = None  # None: no services besides what tests add
    internal_url: str = "http://core:8000"
    refresh_ttl_seconds: PositiveInt = 604_800  # 7 days
    log_level: str = "INFO"
    readiness_timeout_seconds: PositiveInt = 2
    telegram_url: str | None = None
    notify_timeout_seconds: PositiveFloat = 3
    mfa_required: bool = True
    mfa_key: SecretStr | None = None

    @property
    def public_host(self) -> str:
        """Host part of the origin; tells dev and staging apart in an authenticator app."""
        return urlparse(self.public_origin).hostname or self.public_origin

    @field_validator("mfa_key")
    @classmethod
    def _check_key(cls, value: SecretStr | None) -> SecretStr | None:
        # Compose passes a variable nobody set as an empty string.
        if value is None or not value.get_secret_value():
            return None
        decode_key(value.get_secret_value())
        return value

    @model_validator(mode="after")
    def _require_key_with_mfa(self) -> Self:
        if self.mfa_required and self.mfa_key is None:
            message = "HUB_CORE_MFA_KEY is required unless HUB_CORE_MFA_REQUIRED=false"
            raise ValueError(message)
        return self
