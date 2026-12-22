"""`TradingSettings`: defaults, Decimal parsing and the testnet-only rule."""

from decimal import Decimal

import pytest
from pydantic import ValidationError

from trading.settings import TradingSettings


def test_settings_refuse_mainnet(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("HUB_TRADING_BYBIT_ENVIRONMENT", "mainnet")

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
    assert settings.symbols == ("BTCUSDT", "ETHUSDT")
    assert settings.max_leverage == 3
    assert settings.max_trades_per_day == 5
    assert settings.max_margin_fraction == Decimal("0.2")
    assert settings.max_price_drift == Decimal("0.003")
    assert settings.approval_ttl_seconds == 600
    assert settings.starting_equity == Decimal(10000)
