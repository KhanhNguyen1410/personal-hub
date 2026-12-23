"""Exception tree of `telegram-bot`."""


class TelegramBotError(Exception):
    """Base of all `telegram-bot` errors."""


class MalformedCallback(TelegramBotError):  # noqa: N818 - bad input, not a failure of ours
    """`callback_data` that this bot did not make (edited by hand, or from another bot)."""


class CoreUnavailable(TelegramBotError):  # noqa: N818 - a state of core
    """`core` could not be asked (network, timeout, 5xx, or no service token)."""


class TelegramUnavailable(TelegramBotError):  # noqa: N818 - a state of the Bot API
    """The Telegram Bot API refused or did not answer a send."""


class TradingUnavailable(TelegramBotError):  # noqa: N818 - a state of trading
    """`trading` did not confirm the kill switch (network, timeout, unexpected answer, no token)."""
