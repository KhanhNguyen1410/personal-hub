"""Configuration of the `trading` service, read from `HUB_TRADING_*` variables."""

from decimal import Decimal
from typing import Literal

from pydantic import PositiveFloat, PositiveInt
from pydantic_settings import BaseSettings, SettingsConfigDict


class TradingSettings(BaseSettings):
    """Settings of one `trading` process.

    Every percentage is a fraction (`0.01` is 1 %) and a `Decimal`: pydantic parses the env string
    without going through `float`.

    Attributes:
        log_level: Root log level.
        readiness_timeout_seconds: How long `/health/ready` waits for the database.
        core_url: `core` inside the Compose network (worker: approvals, notifications).
        request_timeout_seconds: Timeout of one HTTP call to core or to the exchange.
        bybit_environment: Only `testnet` in P4; mainnet is refused at startup.
        bybit_base_url: Bybit REST host used for trading.
        history_base_url: Public mainnet host, only for historical candles (no key needed).
        recv_window_ms: Bybit `recv_window` of signed requests.
        symbols: Pairs the scan watches.
        interval_minutes: Candle interval.
        risk_per_trade: Share of equity risked per trade (distance to stop-loss sets the size).
        max_daily_loss: Daily loss, as a share of equity, that locks trading until the next day.
        max_trades_per_day: Most trades opened per business day.
        max_leverage: Highest leverage allowed.
        max_margin_fraction: Largest share of equity used as margin by one trade.
        approval_ttl_seconds: How long a trade waits for approval.
        max_price_drift: Largest move from the signal price before an approved trade is cancelled.
        taker_fee: Taker fee rate (backtest and sizing).
        backtest_slippage: Slippage rate assumed by the backtest.
        starting_equity: Starting capital of a backtest only.
    """

    # JAVA≈: @ConfigurationProperties("hub.trading"); đọc từ biến môi trường tiền tố HUB_TRADING_.
    model_config = SettingsConfigDict(env_prefix="HUB_TRADING_", frozen=True)

    log_level: str = "INFO"
    readiness_timeout_seconds: PositiveInt = 2
    core_url: str = "http://core:8000"
    request_timeout_seconds: PositiveFloat = 10
    # WATCH: P4 chỉ testnet; mainnet mở ở P8. Literal làm settings từ chối giá trị khác lúc
    # khởi động.
    bybit_environment: Literal["testnet"] = "testnet"
    bybit_base_url: str = "https://api-testnet.bybit.com"
    history_base_url: str = "https://api.bybit.com"
    recv_window_ms: PositiveInt = 5000
    symbols: tuple[str, ...] = ("BTCUSDT", "ETHUSDT")
    interval_minutes: Literal[15] = 15
    risk_per_trade: Decimal = Decimal("0.01")
    max_daily_loss: Decimal = Decimal("0.03")
    max_trades_per_day: PositiveInt = 5
    max_leverage: PositiveInt = 3
    max_margin_fraction: Decimal = Decimal("0.2")
    approval_ttl_seconds: PositiveInt = 600
    max_price_drift: Decimal = Decimal("0.003")
    taker_fee: Decimal = Decimal("0.00055")
    backtest_slippage: Decimal = Decimal("0.0002")
    starting_equity: Decimal = Decimal(10000)
