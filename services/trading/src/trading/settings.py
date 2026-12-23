"""Configuration of the `trading` service, read from `HUB_TRADING_*` variables."""

from decimal import Decimal
from typing import Annotated, Final, Literal

from pydantic import Field, PositiveFloat, PositiveInt
from pydantic_settings import BaseSettings, SettingsConfigDict

from trading.domain.sizing import RiskLimits

# WATCH: phần trăm là phân số trong (0, 1]. Không chặn thì `HUB_TRADING_MAX_DAILY_LOSS=3` (ý là 3 %)
# bị đọc thành 300 % và risk gate không bao giờ khoá.
Fraction = Annotated[Decimal, Field(gt=0, le=1)]
# WATCH: phí hay trượt giá âm làm rủi ro mỗi đơn vị nhỏ đi, tức là lệnh TO hơn.
CostRate = Annotated[Decimal, Field(ge=0, lt=1)]
# Ruling P4 Task 3: trần cứng 10x dù config ghi cao hơn; đòn bẩy đã chốt là 3x.
LEVERAGE_HARD_CAP: Final = 10
# Cùng khoảng TTL mà `core` nhận khi tạo approval (MIN_TTL, MAX_TTL); trading không import core.
MIN_APPROVAL_TTL_SECONDS: Final = 30
MAX_APPROVAL_TTL_SECONDS: Final = 86_400


class TradingSettings(BaseSettings):
    """Settings of one `trading` process.

    Every percentage is a fraction (`0.01` is 1 %) and a `Decimal`: pydantic parses the env string
    without going through `float`.

    Attributes:
        log_level: Root log level.
        readiness_timeout_seconds: How long `/health/ready` waits for the database.
        core_url: `core` inside the Compose network (worker: approvals, notifications).
        request_timeout_seconds: Timeout of one HTTP call to core or to the exchange.
        bybit_environment: Only `testnet` in P4; `mainnet` is refused at startup.
        bybit_base_url: Bybit REST host used for trading.
        recv_window_ms: How long after its timestamp Bybit still accepts a signed request.
        market_base_url: Public Bybit host for prices and candles (`GET /v5/market/*`, no key).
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
    # WATCH: P4 chỉ testnet (mainnet ở P8); Literal từ chối giá trị khác lúc khởi động.
    bybit_environment: Literal["testnet"] = "testnet"
    bybit_base_url: str = "https://api-testnet.bybit.com"
    market_base_url: str = "https://api.bybit.com"
    recv_window_ms: PositiveInt = 5000
    symbols: tuple[str, ...] = ("BTCUSDT", "ETHUSDT")
    # Only 15 works; bounds instead of `Literal[15]`, which refuses the env string "15".
    interval_minutes: Annotated[int, Field(ge=15, le=15)] = 15
    risk_per_trade: Fraction = Decimal("0.01")
    max_daily_loss: Fraction = Decimal("0.03")
    max_trades_per_day: PositiveInt = 5
    max_leverage: Annotated[int, Field(ge=1, le=LEVERAGE_HARD_CAP)] = 3
    max_margin_fraction: Fraction = Decimal("0.2")
    approval_ttl_seconds: Annotated[
        int, Field(ge=MIN_APPROVAL_TTL_SECONDS, le=MAX_APPROVAL_TTL_SECONDS)
    ] = 600
    max_price_drift: Fraction = Decimal("0.003")
    taker_fee: CostRate = Decimal("0.00055")
    backtest_slippage: CostRate = Decimal("0.0002")
    starting_equity: Decimal = Decimal(10000)

    def risk_limits(self) -> RiskLimits:
        """The §4.1 limits and the cost rates, as the domain wants them (worker and backtest)."""
        return RiskLimits(
            risk_per_trade=self.risk_per_trade,
            max_daily_loss=self.max_daily_loss,
            max_margin_fraction=self.max_margin_fraction,
            max_trades_per_day=self.max_trades_per_day,
            max_leverage=self.max_leverage,
            taker_fee=self.taker_fee,
            slippage=self.backtest_slippage,
        )
