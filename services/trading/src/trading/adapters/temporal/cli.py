"""Operator commands: `download-candles`, `backtest`, `record-fixtures`, `inspect`.

Task 8 adds the Temporal ones.
"""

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
from trading.adapters.okx.client import OkxClient
from trading.adapters.okx.exchange import OkxExchange
from trading.adapters.okx.history import CandleQuery, download_candles, download_instrument
from trading.adapters.okx.recorder import record_private, record_public
from trading.domain.backtest import BacktestConfig, BacktestReport, report_to_json, run_backtest
from trading.domain.sizing import RiskLimits
from trading.domain.strategies import STRATEGIES
from trading.secrets import OkxCredentials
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
        query = CandleQuery(symbol=symbol, start=start, end=end)
        candles = [c async for c in download_candles(http, query)]
        rules = await download_instrument(http, symbol=symbol)
    comment = (
        f"OKX v5 /market/history-candles {symbol} 15m, {start:%Y-%m-%d} to {end:%Y-%m-%d} UTC, "
        f"downloaded {datetime.now(UTC):%Y-%m-%d} from {settings.history_base_url}"
    )
    write_candles_csv(out, candles, comment=comment)
    write_instrument_json(instrument_path(out), rules)
    return len(candles)


async def record_fixtures(settings: TradingSettings, out: Path, *, public_only: bool) -> list[str]:
    """Record OKX answers into `out`; only the private walk reads the secret files."""
    credentials = None if public_only else OkxCredentials()
    client = OkxClient(settings, credentials)
    try:
        written = await record_public(client, out, symbols=settings.symbols)
        if not public_only:
            written += await record_private(client, out, symbol=settings.symbols[0])
    finally:
        await client.aclose()
    return written


async def inspect(settings: TradingSettings) -> dict[str, object]:
    """Equity and open positions as JSON-ready values (strings for numbers); never the key."""
    client = OkxClient(settings, OkxCredentials())
    try:
        exchange = OkxExchange(client)
        await exchange.ensure_net_mode()
        balance = await exchange.equity()
        positions = await exchange.positions()
    finally:
        await client.aclose()
    return {
        "environment": settings.okx_environment,
        "equity": str(balance.equity),
        "available": str(balance.available),
        "positions": [
            {
                "symbol": p.symbol,
                "side": p.side.value,
                "size": str(p.size),
                "entry_price": str(p.entry_price),
                "mark_price": str(p.mark_price),
                "stop_loss": None if p.stop_loss is None else str(p.stop_loss),
                "take_profit": None if p.take_profit is None else str(p.take_profit),
                "unrealized_pnl": str(p.unrealized_pnl),
            }
            for p in positions
        ],
    }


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
    rec = sub.add_parser("record-fixtures", help="record OKX answers as test fixtures")
    rec.add_argument("--out", required=True, type=Path)
    rec.add_argument("--public-only", action="store_true", help="no key: market data only")
    sub.add_parser("inspect", help="print equity and open positions as JSON")
    return parser


def main(argv: Sequence[str] | None = None) -> int:
    args = _parser().parse_args(argv)
    settings = TradingSettings()
    if args.command == "download-candles":
        request = DownloadRequest(symbol=args.symbol, start=args.start, end=args.end, out=args.out)
        count = asyncio.run(download(settings, request))
        sys.stdout.write(f"{count} candles -> {args.out}\n")
        return 0
    if args.command == "record-fixtures":
        written = asyncio.run(record_fixtures(settings, args.out, public_only=args.public_only))
        sys.stdout.write("\n".join(f"{args.out / n}.json" for n in written) + "\n")
        return 0
    if args.command == "inspect":
        sys.stdout.write(json.dumps(asyncio.run(inspect(settings)), indent=2) + "\n")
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
