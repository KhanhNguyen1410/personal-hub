"""Metrics of a backtest report, on four trades worked out by hand."""

from datetime import UTC, datetime
from decimal import Decimal

from trading.domain.backtest import BacktestTrade, build_report, report_to_json
from trading.domain.market import Side

AT = datetime(2026, 1, 1, tzinfo=UTC)


def trade(pnl: str) -> BacktestTrade:
    return BacktestTrade(
        side=Side.BUY,
        entry_at=AT,
        exit_at=AT,
        entry=Decimal(100),
        exit=Decimal(101),
        qty=Decimal(1),
        pnl=Decimal(pnl),
        fees=Decimal(0),
        exit_reason="take_profit",
    )


def test_metrics_win_rate_profit_factor_expectancy_drawdown() -> None:
    trades = tuple(trade(p) for p in ("100", "-50", "40", "-20"))

    report = build_report(trades, Decimal(900))

    assert report.final_equity == Decimal(970)
    assert report.net_pnl == Decimal(70)
    assert report.win_rate == Decimal("0.5")
    assert report.profit_factor == Decimal(2)
    assert report.expectancy == Decimal("17.5")
    # Peak 1000 after the first trade, trough 950 after the second.
    assert report.max_drawdown == Decimal("0.05")


def test_profit_factor_is_none_without_losing_trades() -> None:
    report = build_report((trade("10"), trade("5")), Decimal(1000))

    assert report.profit_factor is None
    assert report.max_drawdown == Decimal(0)


def test_report_without_trades_is_all_zero() -> None:
    report = build_report((), Decimal(1000))

    zero = Decimal(0)
    assert (report.net_pnl, report.win_rate, report.expectancy, report.max_drawdown) == (zero,) * 4
    assert report.profit_factor is None


def test_report_json_has_string_numbers_in_stable_order() -> None:
    report = build_report((trade("10"),), Decimal(1000))

    data = report_to_json(report)

    assert list(data) == [
        "trades",
        "final_equity",
        "net_pnl",
        "win_rate",
        "profit_factor",
        "expectancy",
        "max_drawdown",
    ]
    assert data["final_equity"] == "1010"
    assert data["profit_factor"] is None
    assert data["trades"][0]["entry_at"] == "2026-01-01T00:00:00+00:00"  # type: ignore[index]
    assert data["trades"][0]["pnl"] == "10"  # type: ignore[index]
