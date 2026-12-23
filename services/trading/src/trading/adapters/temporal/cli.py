"""Operator commands: `download-candles`, `backtest`, `record-fixtures`, `inspect`,
`resolve-trade`, and the Temporal ones: `force-signal`, `scan-now`."""

import argparse
import asyncio
import json
import sys
import uuid
from collections.abc import Sequence
from dataclasses import dataclass
from datetime import UTC, date, datetime
from decimal import Decimal
from pathlib import Path
from typing import Final

import httpx
from temporalio.client import Client
from temporalio.common import WorkflowIDReusePolicy

from hub_common.db import DatabaseSettings, create_database_engine
from hub_common.temporal import TemporalSettings, connect
from trading.adapters.bybit.client import BybitClient
from trading.adapters.bybit.exchange import BybitExchange
from trading.adapters.bybit.history import CandleQuery, download_candles, download_instrument
from trading.adapters.bybit.recorder import record_private, record_public
from trading.adapters.candles_csv import read_candles_csv, write_candles_csv
from trading.adapters.db.trades import SqlTradeJournal
from trading.adapters.instrument_json import read_instrument_json, write_instrument_json
from trading.adapters.temporal.activities import SignalDTO
from trading.adapters.temporal.ops_workflows import ScanInput, ScanWorkflow
from trading.adapters.temporal.workflows import (
    TASK_QUEUE,
    TradeInput,
    TradeWorkflow,
    trade_workflow_id,
)
from trading.application.ports import PositionReader
from trading.application.resolve import ResolveTrade
from trading.domain.backtest import BacktestConfig, BacktestReport, report_to_json, run_backtest
from trading.domain.errors import ResolveRefused
from trading.domain.market import Side, Signal
from trading.domain.strategies import STRATEGIES, manual_signal
from trading.secrets import BybitCredentials
from trading.settings import TradingSettings

INSTRUMENT_SUFFIX = ".instrument.json"
DEFAULT_STOP_PCT: Final = Decimal("0.01")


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
        f"Bybit v5 /market/kline linear {symbol} 15m, {start:%Y-%m-%d} to {end:%Y-%m-%d} UTC, "
        f"downloaded {datetime.now(UTC):%Y-%m-%d} from {settings.history_base_url}"
    )
    write_candles_csv(out, candles, comment=comment)
    write_instrument_json(instrument_path(out), rules)
    return len(candles)


async def record_fixtures(settings: TradingSettings, out: Path, *, public_only: bool) -> list[str]:
    """Record Bybit answers into `out`; only the private walk reads the secret files."""
    credentials = None if public_only else BybitCredentials()
    client = BybitClient(settings, credentials)
    try:
        written = await record_public(client, out, symbols=settings.symbols)
        if not public_only:
            written += await record_private(client, out, symbol=settings.symbols[0])
    finally:
        await client.aclose()
    return written


async def describe_account(exchange: PositionReader, *, environment: str) -> dict[str, object]:
    """Equity and open positions as JSON-ready values (strings for numbers); never a key."""
    balance = await exchange.equity()
    positions = await exchange.positions()
    return {
        "environment": environment,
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


async def inspect(settings: TradingSettings) -> dict[str, object]:
    client = BybitClient(settings, BybitCredentials())
    try:
        exchange = BybitExchange(client)
        await exchange.ensure_one_way_mode(settings.symbols)
        return await describe_account(exchange, environment=settings.bybit_environment)
    finally:
        await client.aclose()


async def resolve_trade(
    settings: TradingSettings, trade_id: uuid.UUID, *, reason: str, without_pnl: bool = False
) -> Decimal | None:
    """End an `unknown` trade the exchange holds nothing of; the booked PnL, if there is one."""
    client = BybitClient(settings, BybitCredentials())
    engine = create_database_engine(DatabaseSettings())
    try:
        resolve = ResolveTrade(
            exchange=BybitExchange(client),
            journal=SqlTradeJournal(engine),
            clock=lambda: datetime.now(UTC),
        )
        return await resolve(trade_id, reason=reason, without_pnl=without_pnl)
    finally:
        await engine.dispose()
        await client.aclose()


async def start_manual_trade(client: Client, signal: Signal, *, approval_ttl_seconds: int) -> str:
    """Start the normal `TradeWorkflow` for a hand-made signal: risk gate and approval still run."""
    dto = SignalDTO.from_domain(signal)
    workflow_id = trade_workflow_id(dto)
    await client.start_workflow(
        TradeWorkflow.run,
        TradeInput(signal=dto, approval_ttl_seconds=approval_ttl_seconds),
        id=workflow_id,
        task_queue=TASK_QUEUE,
        id_reuse_policy=WorkflowIDReusePolicy.REJECT_DUPLICATE,
    )
    return workflow_id


async def start_scan_now(client: Client, *, approval_ttl_seconds: int, now: datetime) -> str:
    workflow_id = f"trading.scan-now.{int(now.timestamp())}"
    await client.start_workflow(
        ScanWorkflow.run,
        ScanInput(approval_ttl_seconds=approval_ttl_seconds),
        id=workflow_id,
        task_queue=TASK_QUEUE,
    )
    return workflow_id


async def force_signal(
    settings: TradingSettings, *, symbol: str, side: Side, stop_pct: Decimal
) -> str:
    """Price from the exchange (public data, no key), then the normal trade workflow."""
    http = BybitClient(settings, None)
    try:
        price = await BybitExchange(http).last_price(symbol)
    finally:
        await http.aclose()
    now = datetime.now(UTC).replace(microsecond=0)
    signal = manual_signal(
        symbol=symbol, side=side, price=price, stop_pct=stop_pct, candle_open_at=now
    )
    client: Client = await connect(TemporalSettings())
    return await start_manual_trade(
        client, signal, approval_ttl_seconds=settings.approval_ttl_seconds
    )


async def scan_now(settings: TradingSettings) -> str:
    client: Client = await connect(TemporalSettings())
    return await start_scan_now(
        client, approval_ttl_seconds=settings.approval_ttl_seconds, now=datetime.now(UTC)
    )


def backtest_config(settings: TradingSettings, csv_path: Path) -> BacktestConfig:
    return BacktestConfig(
        limits=settings.risk_limits(),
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


def _reason(text: str) -> str:
    # `make trading-resolve` without `reason` passes "": refuse before anything is contacted.
    if not text.strip():
        message = "a reason is required, it must not be blank"
        raise argparse.ArgumentTypeError(message)
    return text.strip()


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="trading-cli")
    sub = parser.add_subparsers(dest="command", required=True)
    dl = sub.add_parser("download-candles", help="download closed 15m candles from public Bybit")
    dl.add_argument("--symbol", required=True)
    dl.add_argument("--start", required=True, type=_day, help="YYYY-MM-DD (UTC, inclusive)")
    dl.add_argument("--end", required=True, type=_day, help="YYYY-MM-DD (UTC, exclusive)")
    dl.add_argument("--out", required=True, type=Path)
    bt = sub.add_parser("backtest", help="run a strategy over a candle file")
    bt.add_argument("--strategy", required=True, choices=sorted(STRATEGIES))
    bt.add_argument("--file", required=True, type=Path)
    bt.add_argument("--json-out", type=Path, help="also write the report as JSON (golden file)")
    rec = sub.add_parser("record-fixtures", help="record Bybit answers as test fixtures")
    rec.add_argument("--out", required=True, type=Path)
    rec.add_argument("--public-only", action="store_true", help="no key: market data only")
    sub.add_parser("inspect", help="print equity and open positions as JSON")
    rt = sub.add_parser(
        "resolve-trade", help="close an `unknown` trade the exchange has no order or position of"
    )
    rt.add_argument("--trade-id", required=True, type=uuid.UUID)
    rt.add_argument(
        "--reason", required=True, type=_reason, help="what you checked; kept in the journal"
    )
    rt.add_argument(
        "--without-pnl",
        action="store_true",
        help="a filled trade whose close the exchange never published: leave its PnL empty",
    )
    fs = sub.add_parser(
        "force-signal", help="start a trade from a hand-made signal (still approved)"
    )
    fs.add_argument("--symbol", required=True)
    fs.add_argument("--side", required=True, choices=[s.value for s in Side])
    fs.add_argument("--stop-pct", type=Decimal, default=DEFAULT_STOP_PCT)
    sub.add_parser("scan-now", help="start a scan now instead of waiting for the Schedule")
    return parser


def _download(settings: TradingSettings, args: argparse.Namespace) -> None:
    request = DownloadRequest(symbol=args.symbol, start=args.start, end=args.end, out=args.out)
    count = asyncio.run(download(settings, request))
    sys.stdout.write(f"{count} candles -> {args.out}\n")


def _record(settings: TradingSettings, args: argparse.Namespace) -> None:
    written = asyncio.run(record_fixtures(settings, args.out, public_only=args.public_only))
    sys.stdout.write("\n".join(f"{args.out / n}.json" for n in written) + "\n")


def _inspect(settings: TradingSettings, _: argparse.Namespace) -> None:
    sys.stdout.write(json.dumps(asyncio.run(inspect(settings)), indent=2) + "\n")


def _resolve_trade(settings: TradingSettings, args: argparse.Namespace) -> None:
    try:
        pnl = asyncio.run(
            resolve_trade(settings, args.trade_id, reason=args.reason, without_pnl=args.without_pnl)
        )
    except ResolveRefused as err:
        message = f"refused: {err}"
        raise SystemExit(message) from err
    sys.stdout.write(f"{args.trade_id} closed, pnl {'unknown' if pnl is None else pnl}\n")


def _force_signal(settings: TradingSettings, args: argparse.Namespace) -> None:
    workflow_id = asyncio.run(
        force_signal(settings, symbol=args.symbol, side=Side(args.side), stop_pct=args.stop_pct)
    )
    sys.stdout.write(f"{workflow_id}\n")


def _scan_now(settings: TradingSettings, _: argparse.Namespace) -> None:
    sys.stdout.write(asyncio.run(scan_now(settings)) + "\n")


def _backtest(settings: TradingSettings, args: argparse.Namespace) -> None:
    report = run_backtest(
        read_candles_csv(args.file),
        STRATEGIES[args.strategy],
        backtest_config(settings, args.file),
    )
    sys.stdout.write(summary(report) + "\n")
    if args.json_out is not None:
        text = json.dumps(report_to_json(report), indent=2) + "\n"
        args.json_out.write_text(text, encoding="utf-8")


COMMANDS: Final = {
    "download-candles": _download,
    "record-fixtures": _record,
    "inspect": _inspect,
    "resolve-trade": _resolve_trade,
    "force-signal": _force_signal,
    "scan-now": _scan_now,
    "backtest": _backtest,
}


def main(argv: Sequence[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    COMMANDS[args.command](TradingSettings(), args)
    return 0


if __name__ == "__main__":
    sys.exit(main())
