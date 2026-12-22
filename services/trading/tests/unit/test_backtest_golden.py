"""Golden backtest: real BTC-USDT-SWAP candles of November 2026, results pinned byte for byte.

WATCH: a diff here means the simulation rules or a strategy changed. Run `make backtest-golden`
and explain the new numbers in the commit; never edit a golden file by hand.
"""

import json
from decimal import Decimal
from pathlib import Path

import pytest
from builders import limits

from trading.adapters.candles_csv import read_candles_csv
from trading.adapters.instrument_json import read_instrument_json
from trading.domain.backtest import BacktestConfig, report_to_json, run_backtest
from trading.domain.strategies import STRATEGIES

FIXTURES = Path(__file__).parent.parent / "fixtures"
CANDLES = FIXTURES / "candles" / "BTC-USDT-SWAP_15m_2026-11.csv"
INSTRUMENT = CANDLES.with_name(CANDLES.name + ".instrument.json")


def _config() -> BacktestConfig:
    # Literal values on purpose: the golden must not move when someone edits a default.
    return BacktestConfig(
        limits=limits(),
        rules=read_instrument_json(INSTRUMENT),
        starting_equity=Decimal(10000),
        taker_fee=Decimal("0.0005"),
        slippage=Decimal("0.0002"),
    )


@pytest.mark.parametrize("strategy", ["rsi_trend", "breakout_retest"])
def test_backtest_matches_golden_file(strategy: str) -> None:
    golden = FIXTURES / "golden" / f"BTC-USDT-SWAP_15m_2026-11_{strategy}.json"

    report = run_backtest(read_candles_csv(CANDLES), STRATEGIES[strategy], _config())

    assert json.loads(json.dumps(report_to_json(report))) == json.loads(
        golden.read_text(encoding="utf-8")
    )


@pytest.mark.parametrize("strategy", ["rsi_trend", "breakout_retest"])
def test_backtest_is_reproducible(strategy: str) -> None:
    first = run_backtest(read_candles_csv(CANDLES), STRATEGIES[strategy], _config())
    second = run_backtest(read_candles_csv(CANDLES), STRATEGIES[strategy], _config())

    assert report_to_json(first) == report_to_json(second)
