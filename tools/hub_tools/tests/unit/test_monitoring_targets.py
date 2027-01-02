"""Prometheus is told only about services that should be running."""

import json
from pathlib import Path

import pytest

from hub_tools.monitoring_targets import main, targets_for


def addresses(*profiles: str) -> set[str]:
    return {address for group in targets_for(profiles) for address in group["targets"]}


def test_only_enabled_profiles_become_targets() -> None:
    assert addresses("web", "learning", "observability") == {"core:9464", "learning:9464"}


def test_core_is_always_a_target() -> None:
    assert addresses() == {"core:9464"}


@pytest.mark.parametrize(
    ("profile", "worker"),
    [
        ("engine", "learning-worker"),
        ("trading-worker", "trading-worker"),
        ("ops-worker", "ops-worker"),
    ],
)
def test_workers_expose_their_own_port_and_the_sdk_port(profile: str, worker: str) -> None:
    groups = [g for g in targets_for([profile]) if g["labels"]["service"] == worker]

    assert [(g["targets"], g["labels"]["port"]) for g in groups] == [
        ([f"{worker}:9464"], "app"),
        ([f"{worker}:9465"], "temporal"),
    ]


def test_the_trading_profile_does_not_expect_the_worker_that_holds_the_key() -> None:
    assert addresses("trading") == {"core:9464", "trading:9464"}


def test_the_ops_profile_expects_the_api() -> None:
    assert addresses("ops") == {"core:9464", "ops:9464"}


def test_the_telegram_profile_expects_the_bot() -> None:
    assert addresses("telegram") == {"core:9464", "telegram-bot:9464"}


def test_main_writes_the_file_prometheus_reads(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.chdir(tmp_path)

    assert main(["trading"]) == 0

    written = json.loads((tmp_path / "var/monitoring/targets.json").read_text(encoding="utf-8"))
    assert written == targets_for(["trading"])
