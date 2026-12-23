"""The worker registers every activity the four workflows call, and nothing twice.

A workflow that names an activity the worker does not know fails at run time, at night, with no
one watching: this is the check that catches it at `make test`.
"""

import logging
from collections import Counter
from decimal import Decimal
from pathlib import Path
from typing import Final

from pydantic import SecretStr
from temporalio import activity

from hub_common.auth import ServiceClientSettings
from hub_common.db import DatabaseSettings
from trading.bootstrap import build_worker_dependencies, risk_limits
from trading.secrets import BybitCredentials
from trading.settings import TradingSettings
from trading.worker import WORKFLOWS, quiet_http_logs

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


def credentials(secrets_dir: Path) -> BybitCredentials:
    # Built from keywords, never from /run/secrets; the values are placeholders. The empty
    # `secrets_dir` keeps pydantic-settings from warning that /run/secrets does not exist here.
    return BybitCredentials(
        _secrets_dir=secrets_dir,
        bybit_api_key=SecretStr("k"),
        bybit_api_secret=SecretStr("s"),
    )


async def test_worker_registers_every_activity_the_workflows_call_exactly_once(
    tmp_path: Path,
) -> None:
    database = DatabaseSettings(
        host="localhost", name="hub", user="trading_svc", password=SecretStr("x")
    )
    service = ServiceClientSettings(
        token_url="http://core:8000/v1/auth/token",
        client_id="trading-worker",
        client_secret=SecretStr("secret"),
    )

    async with build_worker_dependencies(
        TradingSettings(), database, service, credentials(tmp_path)
    ) as deps:
        names = Counter(activity._Definition.must_from_callable(a).name for a in deps.activities)
        assert callable(deps.preflight)

    assert set(names) >= REQUIRED
    assert [n for n, count in names.items() if count > 1] == []
    assert not {n for n in names if n not in REQUIRED}, "an activity no workflow calls"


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
