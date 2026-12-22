"""Candle CSV files keep the exchange's decimal strings exactly."""

from datetime import UTC, datetime
from decimal import Decimal
from pathlib import Path

from builders import candles_from_rows

from trading.adapters.candles_csv import read_candles_csv, write_candles_csv
from trading.adapters.instrument_json import read_instrument_json, write_instrument_json
from trading.domain.market import InstrumentRules


def test_csv_round_trip_keeps_decimal_strings(tmp_path: Path) -> None:
    path = tmp_path / "c.csv"
    candles = candles_from_rows(
        [("97450.5", "97400.10", "97420.0"), ("97500", "97410.5", "97490.25")]
    )

    write_candles_csv(path, candles, comment="source: test")

    again = list(read_candles_csv(path))
    assert again == candles
    assert path.read_text(encoding="utf-8").splitlines()[0] == "# source: test"
    assert "97400.10" in path.read_text(encoding="utf-8")


def test_csv_open_time_is_utc_iso(tmp_path: Path) -> None:
    path = tmp_path / "c.csv"
    write_candles_csv(path, candles_from_rows([("2", "1", "1")]), comment="x")

    assert next(iter(read_candles_csv(path))).open_at == datetime(2026, 1, 1, tzinfo=UTC)


def test_instrument_json_round_trip(tmp_path: Path) -> None:
    path = tmp_path / "i.json"
    rules = InstrumentRules(
        symbol="BTCUSDT",
        tick_size=Decimal("0.10"),
        qty_step=Decimal("0.001"),
        min_qty=Decimal("0.001"),
        max_leverage=Decimal("100.00"),
    )

    write_instrument_json(path, rules)

    assert read_instrument_json(path) == rules
