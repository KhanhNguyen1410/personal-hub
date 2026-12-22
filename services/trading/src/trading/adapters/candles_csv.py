"""Candle files for backtests: `symbol,open_at,open,high,low,close,volume`; `#` lines are notes."""

import csv
from collections.abc import Iterable, Iterator
from datetime import datetime
from decimal import Decimal
from pathlib import Path

from trading.domain.market import Candle

HEADER = ("symbol", "open_at", "open", "high", "low", "close", "volume")


def write_candles_csv(path: Path, candles: Iterable[Candle], *, comment: str) -> None:
    """Write `candles` with one comment line saying where the data came from."""
    with path.open("w", encoding="utf-8", newline="\n") as handle:
        handle.write(f"# {comment}\n")
        writer = csv.writer(handle, lineterminator="\n")
        writer.writerow(HEADER)
        for c in candles:
            writer.writerow(
                [c.symbol, c.open_at.isoformat(), c.open, c.high, c.low, c.close, c.volume]
            )


def read_candles_csv(path: Path) -> Iterator[Candle]:
    """Candles in file order; numbers go through `Decimal(str)`, never `float`."""
    with path.open(encoding="utf-8", newline="") as handle:
        lines = (line for line in handle if not line.startswith("#"))
        for row in csv.DictReader(lines):
            yield Candle(
                symbol=row["symbol"],
                open_at=datetime.fromisoformat(row["open_at"]),
                open=Decimal(row["open"]),
                high=Decimal(row["high"]),
                low=Decimal(row["low"]),
                close=Decimal(row["close"]),
                volume=Decimal(row["volume"]),
            )
