"""The worker registers every activity the four workflows call, and nothing twice.

A workflow that names an activity the worker does not know fails at run time, at night, with no
one watching: this is the check that catches it at `make test`.
"""

import logging
from collections import Counter
from decimal import Decimal
from typing import Final

import httpx
import pytest
import respx
from pydantic import SecretStr
from temporalio import activity

from hub_common.auth import ServiceClientSettings
from hub_common.db import DatabaseSettings
from trading.bootstrap import build_worker_dependencies, quiet_http_logs, risk_limits
from trading.domain.errors import ExchangeUnavailable
from trading.settings import TradingSettings
from trading.worker import WORKFLOWS

REQUIRED: Final = {
    "is_halted",
    # TradeWorkflow
    "prepare_trade",
    "recheck_and_size",
    "set_leverage",
    "place_entry",
    "reconcile_entry",
    "verify_stop_loss",
    "emergency_close",
    "reconcile_close",
    "mark_open",
    "mark_order_lost",
    "mark_unknown",
    "mark_failed",
    "mark_declined",
    "mark_cancelled",
    # ScanWorkflow, SyncWorkflow
    "scan_market",
    "sync_account",
    # KillSwitchWorkflow
    "kill_cancel_all",
    "kill_scan",
    "kill_close",
    "kill_reconcile_close",
    "kill_settle",
    # request_approval and notifications (core)
    "create_approval",
    "read_approval",
    "expire_approval",
    "send_notification",
}


DATABASE: Final = DatabaseSettings(
    host="localhost", name="hub", user="trading_svc", password=SecretStr("x")
)
SERVICE: Final = ServiceClientSettings(
    token_url="http://core:8000/v1/auth/token",
    client_id="trading-worker",
    client_secret=SecretStr("secret"),
)
TICKERS: Final = "https://api.bybit.com/v5/market/tickers"


async def test_worker_registers_every_activity_the_workflows_call_exactly_once() -> None:
    async with build_worker_dependencies(TradingSettings(), DATABASE, SERVICE) as deps:
        names = Counter(activity._Definition.must_from_callable(a).name for a in deps.activities)
        assert callable(deps.preflight)

    assert set(names) >= REQUIRED
    assert [n for n, count in names.items() if count > 1] == []
    assert not {n for n in names if n not in REQUIRED}, "an activity no workflow calls"


@respx.mock
async def test_preflight_reads_a_price_of_every_watched_pair() -> None:
    price = {"retCode": 0, "result": {"list": [{"lastPrice": "100"}]}}
    route = respx.get(TICKERS).mock(return_value=httpx.Response(200, json=price))

    async with build_worker_dependencies(TradingSettings(), DATABASE, SERVICE) as deps:
        await deps.preflight()

    asked = [call.request.url.params["symbol"] for call in route.calls]
    assert asked == ["BTCUSDT", "ETHUSDT"]


@respx.mock
async def test_preflight_fails_when_a_pair_has_no_price() -> None:
    respx.get(TICKERS).mock(return_value=httpx.Response(500))

    async with build_worker_dependencies(TradingSettings(), DATABASE, SERVICE) as deps:
        with pytest.raises(ExchangeUnavailable):
            await deps.preflight()


def test_worker_registers_every_workflow_including_the_notification_child() -> None:
    names = {workflow.__name__ for workflow in WORKFLOWS}

    assert names == {
        "TradeWorkflow",
        "ScanWorkflow",
        "SyncWorkflow",
        "KillSwitchWorkflow",
        "NotifyWorkflow",
    }


def test_worker_builds_risk_limits_from_settings_including_fee_and_slippage() -> None:
    settings = TradingSettings(
        taker_fee=Decimal("0.0007"),
        backtest_slippage=Decimal("0.0003"),
        risk_per_trade=Decimal("0.02"),
        max_leverage=2,
    )

    limits = risk_limits(settings)

    assert (limits.taker_fee, limits.slippage) == (Decimal("0.0007"), Decimal("0.0003"))
    assert (limits.risk_per_trade, limits.max_leverage) == (Decimal("0.02"), 2)


def test_worker_keeps_httpx_request_lines_out_of_the_info_log() -> None:
    # One INFO line per exchange request (URL with the query) floods the worker log.
    httpx_logger = logging.getLogger("httpx")
    httpx_logger.setLevel(logging.NOTSET)

    quiet_http_logs()

    assert httpx_logger.getEffectiveLevel() == logging.WARNING
