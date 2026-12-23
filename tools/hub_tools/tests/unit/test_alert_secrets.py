"""`make up` refuses to start monitoring that could not send a single alert."""

from pathlib import Path

import pytest

from hub_tools.alert_secrets import FILES, main


@pytest.fixture
def secrets_dir(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    monkeypatch.setenv("HUB_ALERT_SECRETS_DIR", str(tmp_path))
    return tmp_path


def test_passes_when_both_files_have_content(secrets_dir: Path) -> None:
    for name in FILES:
        (secrets_dir / name).write_text("x", encoding="utf-8")

    assert main(["web", "observability"]) == 0


def test_names_every_missing_file(secrets_dir: Path, capsys: pytest.CaptureFixture[str]) -> None:
    assert main(["observability"]) == 1

    printed = capsys.readouterr().err
    assert all(str(secrets_dir / name) in printed for name in FILES)
    assert "docs/runbooks/alerts.md" in printed


def test_an_empty_file_or_a_directory_is_not_a_secret(secrets_dir: Path) -> None:
    # Docker creates a directory when the file to mount does not exist.
    (secrets_dir / FILES[0]).mkdir()
    (secrets_dir / FILES[1]).touch()

    assert main(["observability"]) == 1


@pytest.mark.usefixtures("secrets_dir")
def test_other_profiles_need_no_alert_secret() -> None:
    assert main(["web", "trading"]) == 0


def test_a_relative_directory_is_read_as_compose_reads_it(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    # Compose resolves it from deploy/compose, not from where make runs.
    secrets = tmp_path / "var" / "secrets"
    secrets.mkdir(parents=True)
    for name in FILES:
        (secrets / name).write_text("x", encoding="utf-8")
    monkeypatch.chdir(tmp_path)
    monkeypatch.delenv("HUB_ALERT_SECRETS_DIR", raising=False)

    assert main(["observability"]) == 0
