"""Exception tree of `trading`; every deliberate error derives from `TradingError`."""


class TradingError(Exception):
    """Base of all `trading` errors."""


class SizeBelowMinimum(TradingError):  # noqa: N818 - reads like the reject reason it maps to
    """The safe size, rounded down to the qty step, is smaller than the exchange minimum."""


class ExchangeError(TradingError):
    """Base of the errors the exchange adapters raise; `code` is OKX's own code, `""` if none."""

    def __init__(self, message: str, *, code: str = "") -> None:
        super().__init__(message)
        self.message = message
        self.code = code


class ExchangeUnavailable(ExchangeError):  # noqa: N818 - names the situation, not a fault class
    """Network, HTTP 5xx or a busy exchange (50011, 50001, 50004, 50013): retrying is safe."""


class ExchangeRejected(ExchangeError):  # noqa: N818 - names the situation, not a fault class
    """The exchange understood the request and refused it (e.g. 51008 no margin): do not retry."""


class ExchangeAuthFailed(ExchangeError):  # noqa: N818 - names the situation, not a fault class
    """Wrong key, signature, passphrase or clock (50102, 50103-50105, 50111-50114): alert."""


class OrderOutcomeUnknown(ExchangeError):  # noqa: N818 - names the situation, not a fault class
    """An order or close was sent and we cannot tell whether it landed: look it up, never resend."""


class PositionModeUnsupported(TradingError):  # noqa: N818 - names the situation, not a fault class
    """The account is not in one-way (net) position mode; we never switch it ourselves."""
