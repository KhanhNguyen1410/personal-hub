"""Exception tree of `trading`; every deliberate error derives from `TradingError`."""

from typing import Final

# `code` of the `ExchangeRejected` an adapter raises when `close_position` finds nothing to close.
NO_POSITION_CODE: Final = "no_position"


class TradingError(Exception):
    """Base of all `trading` errors."""


class SizeBelowMinimum(TradingError):  # noqa: N818 - reads like the reject reason it maps to
    """The safe size, rounded down to the qty step, is smaller than the exchange minimum."""


class ExchangeError(TradingError):
    """Base of the errors the exchange adapters raise; `code` is Bybit's `retCode`, `""` if none."""

    def __init__(self, message: str, *, code: str = "") -> None:
        super().__init__(message)
        self.message = message
        self.code = code


class ExchangeUnavailable(ExchangeError):  # noqa: N818 - names the situation, not a fault class
    """Network, HTTP 5xx or a busy exchange (429, 10000, 10006, 10016, 10018, 10429).

    Retrying a read is safe.
    """


# Bybit's ways to say "too many requests": the read was not served, and waiting is what helps.
RATE_LIMIT_CODES: Final = frozenset({"429", "10006", "10018"})


def is_rate_limited(err: ExchangeError) -> bool:
    return err.code in RATE_LIMIT_CODES


class ExchangeRejected(ExchangeError):  # noqa: N818 - names the situation, not a fault class
    """The exchange understood the request and refused it (e.g. 110007 no margin): do not retry."""


class ExchangeAuthFailed(ExchangeError):  # noqa: N818 - names the situation, not a fault class
    """Nothing raises it since ADR-019 (no key), but the workflows still name it."""


class OrderOutcomeUnknown(ExchangeError):  # noqa: N818 - names the situation, not a fault class
    """An order or close was sent and we cannot tell whether it landed: look it up, never resend."""


class InvalidTransition(TradingError):  # noqa: N818 - names the refused move, not a fault class
    """A trade status change the lifecycle table does not allow (plan decision #12)."""


class TradeNotFound(TradingError):  # noqa: N818 - reads like the 404 it maps to
    """No trade with that id."""


class InvalidCursor(TradingError):  # noqa: N818 - reads like the 400 it maps to
    """A paging cursor this service did not make."""


class KillSwitchNotStarted(TradingError):  # noqa: N818 - names the situation, not a fault class
    """Trading is halted but the workflow that closes positions did not start; call again."""


class NotHalted(TradingError):  # noqa: N818 - names the situation, not a fault class
    """Release was asked while the kill switch is off."""


class ReleaseRefused(TradingError):  # noqa: N818 - names the situation, not a fault class
    """Base of the three reasons a release is refused (Khánh, 22/12/2026); `code` is stable."""

    code = ""


class NoSnapshotAfterHalt(ReleaseRefused):
    """No account snapshot was taken strictly after the halt, so nothing proves the close ran."""

    code = "no_snapshot_after_halt"


class PositionsStillOpen(ReleaseRefused):
    """The latest snapshot (taken after the halt) still shows a position."""

    code = "positions_still_open"


class TradesStillLive(ReleaseRefused):
    """The journal has a trade in `placing`, `open` or `unknown`."""

    code = "trades_still_live"


class ResolveRefused(TradingError):  # noqa: N818 - names the situation, not a fault class
    """An operator asked to end a trade that may still have an order or a position."""


class TradingHalted(TradingError):  # noqa: N818 - names the situation, not a fault class
    """An order was about to be placed while the kill switch is on.

    Task 7 turns this into `rejected_by_risk` (reason `halted`); the plan has no separate status.
    """


class OrderNotFoundYet(TradingError):  # noqa: N818 - names the situation, not a fault class
    """Reconcile found no order with our `clOrdId` (yet): retryable, never a reason to resend."""


class PositionNotVisible(TradingError):  # noqa: N818 - names the situation, not a fault class
    """An entry landed but the exchange shows no position for it yet: retryable."""


class SymbolNotWatched(TradingError):  # noqa: N818 - names the situation, not a fault class
    """Prices were asked for a pair that is not in `HUB_TRADING_SYMBOLS`."""
