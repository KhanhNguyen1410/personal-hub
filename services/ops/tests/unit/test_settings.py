"""`OpsSettings`: the values agreed in the P7 plan."""

from datetime import timedelta
from pathlib import Path

import pytest
from pydantic import ValidationError

from ops.settings import OpsSettings


def test_defaults_are_the_agreed_ones() -> None:
    settings = OpsSettings()

    assert timedelta(seconds=settings.approval_ttl_seconds) == timedelta(hours=1)
    assert timedelta(seconds=settings.ask_again_seconds) == timedelta(hours=6)
    assert settings.runner_socket == Path("/run/hub-runner/runner.sock")
    assert settings.deploys_file == Path("/deploys/history.jsonl")
    assert settings.watched == ("core", "learning", "trading", "learning-worker", "trading-worker")


def test_the_watched_services_come_from_the_environment(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("HUB_OPS_WATCHED", '["core", "learning-worker"]')

    assert OpsSettings().watched == ("core", "learning-worker")


@pytest.mark.parametrize("name", ["HUB_OPS_APPROVAL_TTL_SECONDS", "HUB_OPS_ASK_AGAIN_SECONDS"])
def test_a_wait_of_zero_is_refused(monkeypatch: pytest.MonkeyPatch, name: str) -> None:
    monkeypatch.setenv(name, "0")

    with pytest.raises(ValidationError):
        OpsSettings()


def test_an_unknown_component_stops_the_service(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("HUB_OPS_WATCHED", '["core", "postgres"]')

    with pytest.raises(ValidationError, match="postgres"):
        OpsSettings()
