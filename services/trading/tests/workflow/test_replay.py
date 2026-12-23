"""Recorded histories of the four `trading` workflows replay against today's code.

A change that reorders, adds or drops a command fails here (`workflow.patched` is the way out).
The histories must also be safe to publish: no key, secret or signature, not even inside the
base64 payloads where a plain `grep` would not see them.
"""

import base64
import json
from pathlib import Path

import pytest
from history_secrets import leaks

from hub_common.testing.temporal import replay_directory
from trading.adapters.temporal.ops_workflows import KillSwitchWorkflow, ScanWorkflow, SyncWorkflow
from trading.adapters.temporal.workflows import TradeWorkflow

HISTORIES = Path(__file__).parent / "histories"
EXPECTED = {
    "trade_v1_open",
    "trade_v1_declined",
    "trade_v1_stale",
    "kill_switch_v1",
    "scan_v1",
    "sync_v1_closed",
}


async def test_recorded_trading_workflows_replay() -> None:
    workflows = [TradeWorkflow, ScanWorkflow, SyncWorkflow, KillSwitchWorkflow]

    assert {p.stem for p in HISTORIES.glob("*.json")} == EXPECTED
    assert await replay_directory(HISTORIES, workflows) == len(EXPECTED)


@pytest.mark.parametrize("name", sorted(EXPECTED))
def test_recorded_history_holds_no_secret(name: str) -> None:
    text = (HISTORIES / f"{name}.json").read_text(encoding="utf-8")

    assert leaks(text) == []


@pytest.mark.parametrize(
    "planted",
    [
        "bybit_api_secret",
        "X-BAPI-SIGN",
        "OK-ACCESS-SIGN",
        "passphrase",
        "a1" * 32,  # an HMAC-SHA256 signature in hex
        "Ab3dEf6hIj9lMn2pQr",  # the shape of a Bybit API key (18 mixed characters)
        "Ab3dEf6hIj9lMn2pQrAb3dEf6hIj9lMn2pQr",  # and of its secret (36)
        "/home/someone/project",
    ],
)
def test_scanner_sees_into_base64_payloads(planted: str) -> None:
    data = base64.b64encode(json.dumps({"note": planted}).encode()).decode()
    history = json.dumps({"events": [{"input": {"payloads": [{"data": data}]}}]})

    assert leaks(history) != []
