"""The bot refuses to start without a token, and never prints it."""

import pytest
from pydantic import ValidationError

from telegram_bot.settings import TelegramSettings


def test_empty_bot_token_is_refused() -> None:
    with pytest.raises(ValidationError, match="bot_token"):
        TelegramSettings.model_validate({"bot_token": "", "chat_id": 1})


def test_token_is_hidden_in_repr() -> None:
    settings = TelegramSettings.model_validate({"bot_token": "123:secret", "chat_id": 1})

    assert "123:secret" not in repr(settings)


def test_invalid_settings_never_print_the_value() -> None:
    with pytest.raises(ValidationError) as caught:
        TelegramSettings.model_validate({"bot_token": "123:secret"})

    assert "123:secret" not in str(caught.value)
