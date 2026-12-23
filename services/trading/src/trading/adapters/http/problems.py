"""How each exception of `trading` looks to a client (RFC 9457). Each task adds its own rows."""

from hub_common.web import ProblemSpec
from trading.domain.errors import (
    ExchangeUnavailable,
    InvalidCursor,
    KillSwitchNotStarted,
    NoSnapshotAfterHalt,
    NotHalted,
    PositionsStillOpen,
    SymbolNotWatched,
    TradeNotFound,
    TradesStillLive,
)

PROBLEMS: dict[type[Exception], ProblemSpec] = {
    # Only `/v1/candles` reaches the exchange; its error text has the path, never the host.
    ExchangeUnavailable: ProblemSpec(
        status=503, slug="prices-unavailable", title="Prices unavailable"
    ),
    SymbolNotWatched: ProblemSpec(status=422, slug="symbol-not-watched", title="Unknown pair"),
    InvalidCursor: ProblemSpec(status=400, slug="invalid-cursor", title="Invalid cursor"),
    TradeNotFound: ProblemSpec(status=404, slug="trade-not-found", title="Trade not found"),
    # WATCH: 503 nghĩa là ĐÃ halted nhưng workflow chưa chạy; gọi lại an toàn (cùng halt_id).
    KillSwitchNotStarted: ProblemSpec(
        status=503, slug="kill-switch-not-started", title="Kill switch workflow not started"
    ),
    NoSnapshotAfterHalt: ProblemSpec(
        status=409, slug="no-snapshot-after-halt", title="No account snapshot since the halt"
    ),
    TradesStillLive: ProblemSpec(status=409, slug="trades-still-live", title="Trades still live"),
    PositionsStillOpen: ProblemSpec(
        status=409, slug="positions-still-open", title="Positions still open"
    ),
    NotHalted: ProblemSpec(status=409, slug="not-halted", title="Kill switch is not on"),
}
