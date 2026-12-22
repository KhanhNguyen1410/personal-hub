"""Exception tree of `trading`; every deliberate error derives from `TradingError`."""


class TradingError(Exception):
    """Base of all `trading` errors."""


class SizeBelowMinimum(TradingError):  # noqa: N818 - reads like the reject reason it maps to
    """The safe size, rounded down to the qty step, is smaller than the exchange minimum."""
