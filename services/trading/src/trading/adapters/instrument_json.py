"""Instrument rules next to a candle file, so a backtest rounds like the exchange does."""

import json
from decimal import Decimal
from pathlib import Path

from trading.domain.market import InstrumentRules


def write_instrument_json(path: Path, rules: InstrumentRules) -> None:
    data = {
        "symbol": rules.symbol,
        "tick_size": str(rules.tick_size),
        "qty_step": str(rules.qty_step),
        "min_qty": str(rules.min_qty),
        "max_leverage": str(rules.max_leverage),
    }
    path.write_text(json.dumps(data, indent=2) + "\n", encoding="utf-8")


def read_instrument_json(path: Path) -> InstrumentRules:
    data = json.loads(path.read_text(encoding="utf-8"))
    return InstrumentRules(
        symbol=data["symbol"],
        tick_size=Decimal(data["tick_size"]),
        qty_step=Decimal(data["qty_step"]),
        min_qty=Decimal(data["min_qty"]),
        max_leverage=Decimal(data["max_leverage"]),
    )
