"""The observability smoke runs on its own Compose project, against fakes only."""

import copy
import os
import stat
from pathlib import Path
from typing import Any, Final

import pytest
import yaml

from hub_tools import alert_secrets, obs_stack

ROOT: Final = Path(__file__).parents[4]
ALERTMANAGER_DIR: Final = ROOT / "deploy" / "monitoring" / "alertmanager"


class ComposeLoader(yaml.SafeLoader):
    """Reads Compose's own tags (`!override`, `!reset`) as the plain value under them."""


ComposeLoader.add_multi_constructor(
    "!",
    lambda loader, _, node: loader.construct_sequence(node),
)


def resolved(root: Path) -> dict[str, Any]:
    """What `docker compose config --format json` answers for a safe smoke stack."""
    url = {"HUB_TRADING_MARKET_BASE_URL": "http://bybit-fake:8080"}
    return {
        "name": "personal-hub-obs",
        "services": {"trading": {"environment": url}, "trading-worker": {"environment": url}},
        "secrets": {
            name: {"file": str(root / "var" / "obs-smoke" / name)} for name in alert_secrets.FILES
        },
    }


def test_a_stack_of_fakes_passes_the_check(tmp_path: Path) -> None:
    assert obs_stack.unsafe_settings(resolved(tmp_path), via="hub", root=tmp_path) == []


@pytest.mark.parametrize(
    "host",
    ["https://api-testnet.bybit.com", "https://api.bybit.com", "http://bybit-fake.evil:8080"],
)
@pytest.mark.parametrize("service", ["trading", "trading-worker"])
def test_any_other_exchange_host_is_refused(tmp_path: Path, service: str, host: str) -> None:
    config = copy.deepcopy(resolved(tmp_path))
    config["services"][service]["environment"] = {"HUB_TRADING_MARKET_BASE_URL": host}

    assert obs_stack.unsafe_settings(config, via="hub", root=tmp_path)


def test_a_missing_exchange_host_is_refused(tmp_path: Path) -> None:
    config = copy.deepcopy(resolved(tmp_path))
    config["services"]["trading-worker"]["environment"] = {}

    assert obs_stack.unsafe_settings(config, via="hub", root=tmp_path)


def test_real_alert_bot_files_are_only_allowed_via_telegram(tmp_path: Path) -> None:
    config = resolved(tmp_path)
    for name in alert_secrets.FILES:
        config["secrets"][name]["file"] = str(tmp_path / "var/secrets" / name)

    assert obs_stack.unsafe_settings(config, via="hub", root=tmp_path)
    assert obs_stack.unsafe_settings(config, via="telegram", root=tmp_path) == []


def test_another_compose_project_is_refused(tmp_path: Path) -> None:
    config = {**resolved(tmp_path), "name": "personal-hub-dev"}

    assert obs_stack.unsafe_settings(config, via="hub", root=tmp_path)


def test_every_compose_call_names_the_smoke_project_and_its_overlay() -> None:
    command = obs_stack.compose_command("down")

    assert command[command.index("-p") + 1] == "personal-hub-obs"
    assert "deploy/compose/obs-smoke.yaml" in command
    assert command[-1] == "down"


def test_hub_run_uses_fake_alert_files_and_config() -> None:
    env = obs_stack.environment("hub")

    assert env["HUB_ALERT_SECRETS_DIR"] == "../../var/obs-smoke"
    assert env["HUB_OBS_ALERTMANAGER_CONFIG"] == "alertmanager.smoke.yaml"


def test_telegram_run_uses_the_real_alert_files_and_config() -> None:
    env = obs_stack.environment("telegram")

    assert env["HUB_ALERT_SECRETS_DIR"] == "../../var/secrets"
    assert env["HUB_OBS_ALERTMANAGER_CONFIG"] == "alertmanager.yaml"


def test_secret_readers_run_as_the_owner_of_the_files() -> None:
    # CI runners are not uid 1000, and the fake files are 0600.
    env = obs_stack.environment("hub")

    assert env["HUB_ALERTMANAGER_UID"] == str(os.getuid())


def test_fake_secret_files_are_private_and_can_be_written_twice(tmp_path: Path) -> None:
    obs_stack.write_fake_secrets(tmp_path / "obs")
    obs_stack.write_fake_secrets(tmp_path / "obs")

    files = sorted((tmp_path / "obs").iterdir())
    assert [f.name for f in files] == sorted(obs_stack.FAKE_SECRETS)
    assert {stat.S_IMODE(f.stat().st_mode) for f in files} == {0o600}
    assert alert_secrets.missing_files(tmp_path / "obs") == []


def test_up_refuses_while_the_dev_stack_runs(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    ran: list[list[str]] = []
    monkeypatch.setattr(obs_stack, "running_containers", lambda _: ["abc"])
    monkeypatch.setattr(obs_stack, "run", lambda command, _: ran.append(command))

    assert obs_stack.main(["up"]) == 1

    assert ran == []
    assert "make down" in capsys.readouterr().err


@pytest.mark.parametrize(
    ("command", "test_file"),
    [("smoke", "test_observability.py"), ("paper-smoke", "test_paper_round_trip.py")],
)
def test_each_smoke_command_runs_its_own_test_file(
    monkeypatch: pytest.MonkeyPatch, command: str, test_file: str
) -> None:
    ran: list[list[str]] = []

    def run(argv: list[str], _: object) -> int:
        ran.append(list(argv))
        return 0

    monkeypatch.setattr(obs_stack, "_refusal", lambda *_: None)
    monkeypatch.setattr(obs_stack, "run", run)

    assert obs_stack.main([command]) == 0

    tests = [arg for argv in ran for arg in argv if arg.endswith(".py")]
    assert tests == [f"services/trading/tests/smoke/{test_file}"]


@pytest.mark.parametrize("command", ["smoke", "paper-smoke"])
def test_no_smoke_runs_when_the_stack_is_refused(
    monkeypatch: pytest.MonkeyPatch, command: str
) -> None:
    ran: list[list[str]] = []
    monkeypatch.setattr(obs_stack, "_refusal", lambda *_: "not the smoke stack")
    monkeypatch.setattr(obs_stack, "run", lambda command, _: ran.append(command))

    assert obs_stack.main([command]) == 1
    assert ran == []


def test_smoke_alertmanager_differs_only_in_the_telegram_address() -> None:
    real = yaml.safe_load((ALERTMANAGER_DIR / "alertmanager.yaml").read_text(encoding="utf-8"))
    fake = yaml.safe_load(
        (ALERTMANAGER_DIR / "alertmanager.smoke.yaml").read_text(encoding="utf-8")
    )

    assert fake.pop("global") == {"telegram_api_url": "http://bybit-fake:8080"}
    assert fake == real


def test_smoke_overlay_keeps_the_exchange_inside_the_stack() -> None:
    text = (ROOT / "deploy/compose/obs-smoke.yaml").read_text(encoding="utf-8")
    services = yaml.load(text, Loader=ComposeLoader)["services"]

    for name in ("trading", "trading-worker"):
        url = services[name]["environment"]["HUB_TRADING_MARKET_BASE_URL"]
        assert url == "http://bybit-fake:8080"
        blocked = services[name]["extra_hosts"]
        assert {"api.bybit.com=127.0.0.1", "api-testnet.bybit.com=127.0.0.1"} <= set(blocked)
    assert services["bybit-fake"]["ports"] == ["127.0.0.1:18099:8080"]
