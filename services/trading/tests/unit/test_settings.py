"""`TradingSettings`: defaults, Decimal parsing and the testnet-only rule."""

from decimal import Decimal

import pytest
from pydantic import ValidationError

from trading.settings import TradingSettings


@pytest.mark.parametrize("value", ["mainnet", "live", "demo"])
def test_settings_refuse_anything_but_testnet(value: str, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("HUB_TRADING_BYBIT_ENVIRONMENT", value)

    with pytest.raises(ValidationError):
        TradingSettings()


def test_settings_parse_risk_limits_as_decimal(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("HUB_TRADING_RISK_PER_TRADE", "0.01")
    monkeypatch.setenv("HUB_TRADING_MAX_DAILY_LOSS", "0.025")

    settings = TradingSettings()

    assert settings.risk_per_trade == Decimal("0.01")
    assert isinstance(settings.max_daily_loss, Decimal)
    assert settings.max_daily_loss == Decimal("0.025")


def test_settings_defaults_match_the_agreed_limits() -> None:
    settings = TradingSettings()

    assert settings.bybit_environment == "testnet"
    assert settings.bybit_base_url == "https://api-testnet.bybit.com"
    assert settings.history_base_url == "https://api.bybit.com"
    assert settings.recv_window_ms == 5000
    assert settings.symbols == ("BTCUSDT", "ETHUSDT")
    assert settings.max_leverage == 3
    assert settings.taker_fee == Decimal("0.00055")
    assert settings.max_trades_per_day == 5
    assert settings.max_margin_fraction == Decimal("0.2")
    assert settings.max_price_drift == Decimal("0.003")
    assert settings.approval_ttl_seconds == 600
    assert settings.starting_equity == Decimal(10000)


@pytest.mark.parametrize(
    "name",
    [
        "HUB_TRADING_RISK_PER_TRADE",
        "HUB_TRADING_MAX_DAILY_LOSS",
        "HUB_TRADING_MAX_MARGIN_FRACTION",
        "HUB_TRADING_MAX_PRICE_DRIFT",
    ],
)
@pytest.mark.parametrize("value", ["3", "1.01", "0", "-0.01"])
def test_settings_refuse_fraction_outside_zero_to_one(
    monkeypatch: pytest.MonkeyPatch, name: str, value: str
) -> None:
    # "3" meant as 3 % would otherwise be read as 300 %.
    monkeypatch.setenv(name, value)

    with pytest.raises(ValidationError):
        TradingSettings()


def test_settings_accept_fraction_of_one(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("HUB_TRADING_MAX_MARGIN_FRACTION", "1")

    assert TradingSettings().max_margin_fraction == Decimal(1)


@pytest.mark.parametrize(
    ("name", "value"),
    [
        ("HUB_TRADING_MAX_LEVERAGE", "0"),
        ("HUB_TRADING_MAX_LEVERAGE", "11"),
        ("HUB_TRADING_MAX_TRADES_PER_DAY", "0"),
        ("HUB_TRADING_APPROVAL_TTL_SECONDS", "29"),
        ("HUB_TRADING_APPROVAL_TTL_SECONDS", "86401"),
    ],
)
def test_settings_refuse_limit_out_of_range(
    monkeypatch: pytest.MonkeyPatch, name: str, value: str
) -> None:
    monkeypatch.setenv(name, value)

    with pytest.raises(ValidationError):
        TradingSettings()


def test_settings_accept_leverage_hard_cap_of_ten(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("HUB_TRADING_MAX_LEVERAGE", "10")

    assert TradingSettings().max_leverage == 10


@pytest.mark.parametrize("name", ["HUB_TRADING_TAKER_FEE", "HUB_TRADING_BACKTEST_SLIPPAGE"])
@pytest.mark.parametrize("value", ["-0.0001", "1"])
def test_settings_refuse_a_cost_rate_that_would_enlarge_or_empty_the_order(
    monkeypatch: pytest.MonkeyPatch, name: str, value: str
) -> None:
    monkeypatch.setenv(name, value)

    with pytest.raises(ValidationError):
        TradingSettings()
