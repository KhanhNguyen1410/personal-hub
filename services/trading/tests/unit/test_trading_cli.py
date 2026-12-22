"""CLI additions of Task 8: `force-signal` and `scan-now`."""

from dataclasses import dataclass, field
from datetime import UTC, datetime
from decimal import Decimal
from typing import Any

import pytest

from trading.adapters.temporal.activities import SignalDTO
from trading.adapters.temporal.cli import build_parser, start_manual_trade
from trading.adapters.temporal.workflows import TASK_QUEUE, TradeInput, trade_workflow_id
from trading.domain.market import Side
from trading.domain.strategies import MANUAL_STRATEGY, manual_signal

SYMBOL = "BTC-USDT-SWAP"
OPEN_AT = datetime(2026, 12, 22, 3, 0, 7, tzinfo=UTC)
PRICE = Decimal(100000)


def test_force_signal_builds_two_r_target_from_stop_pct() -> None:
    buy = manual_signal(
        symbol=SYMBOL, side=Side.BUY, price=PRICE, stop_pct=Decimal("0.01"), candle_open_at=OPEN_AT
    )
    sell = manual_signal(
        symbol=SYMBOL, side=Side.SELL, price=PRICE, stop_pct=Decimal("0.01"), candle_open_at=OPEN_AT
    )

    assert (buy.stop_loss, buy.take_profit) == (Decimal(99000), Decimal(102000))
    assert (sell.stop_loss, sell.take_profit) == (Decimal(101000), Decimal(98000))
    assert (buy.strategy, buy.entry, buy.candle_open_at) == (MANUAL_STRATEGY, PRICE, OPEN_AT)
    assert MANUAL_STRATEGY == "manual"


def test_force_signal_keeps_decimal_precision() -> None:
    signal = manual_signal(
        symbol=SYMBOL,
        side=Side.BUY,
        price=Decimal("97450.5"),
        stop_pct=Decimal("0.003"),
        candle_open_at=OPEN_AT,
    )

    risk = signal.entry - signal.stop_loss
    assert risk == Decimal("97450.5") * Decimal("0.003")
    assert signal.take_profit - signal.entry == risk * 2  # exactly 2R, no float in sight


@pytest.mark.parametrize("stop_pct", ["0", "-0.01", "1", "1.5"])
def test_force_signal_refuses_a_stop_that_is_not_a_fraction_of_the_price(stop_pct: str) -> None:
    with pytest.raises(ValueError, match="stop"):
        manual_signal(
            symbol=SYMBOL,
            side=Side.BUY,
            price=PRICE,
            stop_pct=Decimal(stop_pct),
            candle_open_at=OPEN_AT,
        )


def test_force_signal_parses_symbol_side_and_a_one_percent_default_stop() -> None:
    args = build_parser().parse_args(["force-signal", "--symbol", SYMBOL, "--side", "buy"])

    assert (args.command, args.symbol, args.side, args.stop_pct) == (
        "force-signal",
        SYMBOL,
        "buy",
        Decimal("0.01"),
    )


def test_force_signal_refuses_an_unknown_side() -> None:
    with pytest.raises(SystemExit):
        build_parser().parse_args(["force-signal", "--symbol", SYMBOL, "--side", "long"])


def test_scan_now_and_the_existing_commands_still_parse() -> None:
    parser = build_parser()

    assert parser.parse_args(["scan-now"]).command == "scan-now"
    assert parser.parse_args(["inspect"]).command == "inspect"


@dataclass
class RecordingClient:
    started: list[dict[str, Any]] = field(default_factory=list)

    async def start_workflow(self, workflow: Any, arg: Any, **kwargs: Any) -> Any:
        self.started.append({"workflow": workflow, "arg": arg, **kwargs})
        return None


async def test_manual_trade_goes_through_the_normal_trade_workflow_not_around_it() -> None:
    client = RecordingClient()
    signal = manual_signal(
        symbol=SYMBOL, side=Side.BUY, price=PRICE, stop_pct=Decimal("0.01"), candle_open_at=OPEN_AT
    )

    workflow_id = await start_manual_trade(client, signal, approval_ttl_seconds=600)  # type: ignore[arg-type]

    (call,) = client.started
    dto = SignalDTO.from_domain(signal)
    assert workflow_id == trade_workflow_id(dto)
    assert call["id"] == workflow_id
    assert call["task_queue"] == TASK_QUEUE
    assert call["arg"] == TradeInput(signal=dto, approval_ttl_seconds=600)  # risk gate + approval


async def test_scan_now_starts_the_scan_workflow_with_the_configured_ttl() -> None:
    from trading.adapters.temporal.cli import start_scan_now  # noqa: PLC0415
    from trading.adapters.temporal.ops_workflows import ScanInput  # noqa: PLC0415

    client = RecordingClient()

    workflow_id = await start_scan_now(client, approval_ttl_seconds=300, now=OPEN_AT)  # type: ignore[arg-type]

    (call,) = client.started
    assert workflow_id.startswith("trading.scan-now.")
    assert call["id"] == workflow_id
    assert call["task_queue"] == TASK_QUEUE
    assert call["arg"] == ScanInput(approval_ttl_seconds=300)


async def test_inspect_prints_balance_and_positions_but_no_secret() -> None:
    import json  # noqa: PLC0415

    from fake_exchange import FakeExchange  # noqa: PLC0415

    from trading.adapters.temporal.cli import describe_account  # noqa: PLC0415

    exchange = FakeExchange()
    exchange.set_price(SYMBOL, PRICE)

    text = json.dumps(await describe_account(exchange, environment="demo"))

    assert '"environment": "demo"' in text
    assert '"equity": "10000"' in text
    assert not any(w in text.lower() for w in ("secret", "passphrase", "api_key", "apikey"))
