"""The systemd units of the server and the restore commands of the Makefile."""

import configparser
from pathlib import Path

import pytest

from hub_backup import DEFAULT_CONFIG, MAX_AGE

ROOT = Path(__file__).parents[4]
HOST = ROOT / "deploy" / "host"


def unit(name: str) -> configparser.ConfigParser:
    parser = configparser.ConfigParser(interpolation=None, strict=False)
    parser.optionxform = str  # type: ignore[assignment,method-assign]
    parser.read_string((HOST / name).read_text(encoding="utf-8"))
    return parser


def test_the_backup_is_daily_and_catches_up_after_downtime() -> None:
    timer = unit("hub-backup.timer")["Timer"]

    assert timer["OnCalendar"].startswith("*-*-* ")
    assert timer["Persistent"] == "true"
    assert MAX_AGE.total_seconds() > 24 * 3600


@pytest.mark.parametrize(
    ("name", "command"), [("hub-backup", "run"), ("hub-backup-check", "check-age")]
)
def test_each_unit_runs_its_command_as_a_single_job(name: str, command: str) -> None:
    service = unit(f"{name}.service")["Service"]

    assert service["Type"] == "oneshot"
    assert service["ExecStart"] == (
        f"/usr/bin/python3 /usr/local/lib/hub/hub_backup.py --config {DEFAULT_CONFIG} {command}"
    )
    assert "TimeoutStartSec" in service
    assert (HOST / f"{name}.timer").is_file()


def test_the_makefile_lets_the_tools_import_the_script() -> None:
    makefile = (ROOT / "Makefile").read_text(encoding="utf-8")

    for target in ("backup-pull", "restore-drill", "restore", "orphan-files"):
        assert f"\n{target}:\n\tuv run python -m hub_tools." in makefile
        assert target in makefile.split("export PYTHONPATH", 1)[0].splitlines()[-1]
