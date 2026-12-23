"""Bybit API credentials, read from Docker secret files and nowhere else."""

import re
from typing import Final

from pydantic import Field, SecretStr, field_validator
from pydantic_settings import (
    BaseSettings,
    PydanticBaseSettingsSource,
    SettingsConfigDict,
)

SECRETS_DIR: Final = "/run/secrets"
SENDABLE: Final = re.compile(r"[!-~]+")  # printable ASCII, no space


class BybitCredentials(BaseSettings):
    """Key and secret of the Bybit testnet API key.

    Files: `/run/secrets/bybit_api_key`, `bybit_api_secret`. Only `trading-worker` mounts them
    (spec §4.1). Values are `SecretStr`, so `repr` shows `**********`.
    """

    # WATCH: thiếu một file thì pydantic in `input_value=` gồm secret đã đọc được; tắt nó đi.
    model_config = SettingsConfigDict(
        secrets_dir=SECRETS_DIR, frozen=True, hide_input_in_errors=True
    )

    api_key: SecretStr = Field(validation_alias="bybit_api_key")
    api_secret: SecretStr = Field(validation_alias="bybit_api_secret")

    # WATCH: giá trị không đặt được vào header thì h11 ném lỗi kèm nguyên giá trị, tức key vào log.
    @field_validator("api_key", "api_secret")
    @classmethod
    def _fits_in_a_header(cls, value: SecretStr) -> SecretStr:
        if not SENDABLE.fullmatch(value.get_secret_value()):
            message = "must be one word of printable ASCII"
            raise ValueError(message)
        return value

    @classmethod
    def settings_customise_sources(  # noqa: PLR0913, PLR0917 - signature fixed by pydantic
        cls,
        settings_cls: type[BaseSettings],  # noqa: ARG003
        init_settings: PydanticBaseSettingsSource,
        env_settings: PydanticBaseSettingsSource,
        dotenv_settings: PydanticBaseSettingsSource,
        file_secret_settings: PydanticBaseSettingsSource,
    ) -> tuple[PydanticBaseSettingsSource, ...]:
        # WATCH: không đọc biến môi trường hay .env: key chỉ được đến từ file secret, để
        # `docker inspect` không bao giờ thấy nó (plan, Global Constraints).
        del env_settings, dotenv_settings
        return init_settings, file_secret_settings
