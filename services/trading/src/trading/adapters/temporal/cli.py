"""Operator commands: `download-candles` and `backtest` (Task 8 adds the Temporal ones)."""

import argparse
import asyncio
import json
import sys
from collections.abc import Sequence
from dataclasses import dataclass
from datetime import UTC, date, datetime
from pathlib import Path

import httpx

from trading.adapters.candles_csv import read_candles_csv, write_candles_csv
from trading.adapters.instrument_json import read_instrument_json, write_instrument_json
from trading.adapters.okx.history import download_candles, download_instrument
from trading.domain.backtest import BacktestConfig, BacktestReport, report_to_json, run_backtest
from trading.domain.sizing import RiskLimits
from trading.domain.strategies import STRATEGIES
from trading.settings import TradingSettings

INSTRUMENT_SUFFIX = ".instrument.json"


def _day(text: str) -> datetime:
    return datetime.combine(date.fromisoformat(text), datetime.min.time(), tzinfo=UTC)


def instrument_path(csv_path: Path) -> Path:
    return csv_path.with_name(csv_path.name + INSTRUMENT_SUFFIX)


@dataclass(frozen=True, slots=True, kw_only=True)
class DownloadRequest:
    symbol: str
    start: datetime
    end: datetime
    out: Path


async def download(settings: TradingSettings, request: DownloadRequest) -> int:
    """Write candles to `out` and the instrument rules next to it; returns the candle count."""
    symbol, start, end, out = request.symbol, request.start, request.end, request.out
    timeout = settings.request_timeout_seconds
    async with httpx.AsyncClient(base_url=settings.history_base_url, timeout=timeout) as http:
        candles = [c async for c in download_candles(http, symbol=symbol, start=start, end=end)]
        rules = await download_instrument(http, symbol=symbol)
    comment = (
        f"OKX v5 /market/history-candles {symbol} 15m, {start:%Y-%m-%d} to {end:%Y-%m-%d} UTC, "
        f"downloaded {datetime.now(UTC):%Y-%m-%d} from {settings.history_base_url}"
    )
    write_candles_csv(out, candles, comment=comment)
    write_instrument_json(instrument_path(out), rules)
    return len(candles)


def backtest_config(settings: TradingSettings, csv_path: Path) -> BacktestConfig:
    limits = RiskLimits(
        risk_per_trade=settings.risk_per_trade,
        max_daily_loss=settings.max_daily_loss,
        max_margin_fraction=settings.max_margin_fraction,
        max_trades_per_day=settings.max_trades_per_day,
        max_leverage=settings.max_leverage,
        taker_fee=settings.taker_fee,
        slippage=settings.backtest_slippage,
    )
    return BacktestConfig(
        limits=limits,
        rules=read_instrument_json(instrument_path(csv_path)),
        starting_equity=settings.starting_equity,
        taker_fee=settings.taker_fee,
        slippage=settings.backtest_slippage,
    )


def summary(report: BacktestReport) -> str:
    profit_factor = "n/a" if report.profit_factor is None else str(report.profit_factor)
    return "\n".join(
        [
            f"trades        {len(report.trades)}",
            f"final equity  {report.final_equity}",
            f"net pnl       {report.net_pnl}",
            f"win rate      {report.win_rate}",
            f"profit factor {profit_factor}",
            f"expectancy    {report.expectancy}",
            f"max drawdown  {report.max_drawdown}",
        ]
    )


def _parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="trading-cli")
    sub = parser.add_subparsers(dest="command", required=True)
    dl = sub.add_parser("download-candles", help="download closed 15m candles from public OKX")
    dl.add_argument("--symbol", required=True)
    dl.add_argument("--start", required=True, type=_day, help="YYYY-MM-DD (UTC, inclusive)")
    dl.add_argument("--end", required=True, type=_day, help="YYYY-MM-DD (UTC, exclusive)")
    dl.add_argument("--out", required=True, type=Path)
    bt = sub.add_parser("backtest", help="run a strategy over a candle file")
    bt.add_argument("--strategy", required=True, choices=sorted(STRATEGIES))
    bt.add_argument("--file", required=True, type=Path)
    bt.add_argument("--json-out", type=Path, help="also write the report as JSON (golden file)")
    return parser


def main(argv: Sequence[str] | None = None) -> int:
    args = _parser().parse_args(argv)
    settings = TradingSettings()
    if args.command == "download-candles":
        request = DownloadRequest(symbol=args.symbol, start=args.start, end=args.end, out=args.out)
        count = asyncio.run(download(settings, request))
        sys.stdout.write(f"{count} candles -> {args.out}\n")
        return 0
    report = run_backtest(
        read_candles_csv(args.file),
        STRATEGIES[args.strategy],
        backtest_config(settings, args.file),
    )
    sys.stdout.write(summary(report) + "\n")
    if args.json_out is not None:
        text = json.dumps(report_to_json(report), indent=2) + "\n"
        args.json_out.write_text(text, encoding="utf-8")
    return 0


if __name__ == "__main__":
    sys.exit(main())
