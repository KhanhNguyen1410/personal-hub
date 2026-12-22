"""Exception tree of `trading`; every deliberate error derives from `TradingError`."""


class TradingError(Exception):
    """Base of all `trading` errors."""
