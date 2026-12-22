from pathlib import Path

import pytest

from hub_tools.env_file import GENERATED_SECRETS, ensure_env_file, ensure_secrets, main


def test_creates_env_file_from_example(tmp_path: Path) -> None:
    example, target = tmp_path / ".env.example", tmp_path / ".env"
    example.write_text("HUB_DB_NAME=hub\n", encoding="utf-8")

    created = ensure_env_file(example, target)

    assert created is True
    assert target.read_text(encoding="utf-8") == "HUB_DB_NAME=hub\n"


def test_never_overwrites_existing_env_file(tmp_path: Path) -> None:
    example, target = tmp_path / ".env.example", tmp_path / ".env"
    example.write_text("new", encoding="utf-8")
    target.write_text("my-secret", encoding="utf-8")

    created = ensure_env_file(example, target)

    assert created is False
    assert target.read_text(encoding="utf-8") == "my-secret"


def test_main_creates_env_file_in_current_directory(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    (tmp_path / ".env.example").write_text("HUB_DB_NAME=hub\n", encoding="utf-8")
    monkeypatch.chdir(tmp_path)

    exit_code = main()

    assert exit_code == 0
    content = (tmp_path / ".env").read_text(encoding="utf-8")
    assert content.startswith("HUB_DB_NAME=hub\n")
    for name in GENERATED_SECRETS:
        assert f"\n{name}=" in content


def test_missing_secrets_are_generated_and_appended(tmp_path: Path) -> None:
    target = tmp_path / ".env"
    target.write_text("HUB_A=1", encoding="utf-8")  # no trailing newline

    added = ensure_secrets(target, ("HUB_S1", "HUB_S2"))

    lines = target.read_text(encoding="utf-8").splitlines()
    assert added == ["HUB_S1", "HUB_S2"]
    assert lines[0] == "HUB_A=1"
    values = dict(line.split("=", 1) for line in lines[1:])
    assert set(values) == {"HUB_S1", "HUB_S2"}
    assert values["HUB_S1"] != values["HUB_S2"]
    assert all(len(value) >= 43 for value in values.values())


def test_existing_secret_is_kept(tmp_path: Path) -> None:
    target = tmp_path / ".env"
    target.write_text("HUB_S1=mine\n# HUB_S2=commented\n", encoding="utf-8")

    added = ensure_secrets(target, ("HUB_S1", "HUB_S2"))

    assert added == ["HUB_S2"]
    assert "HUB_S1=mine\n" in target.read_text(encoding="utf-8")


def test_main_reports_secret_names_but_not_values(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    (tmp_path / ".env.example").write_text("HUB_DB_NAME=hub\n", encoding="utf-8")
    monkeypatch.chdir(tmp_path)

    main()

    out = capsys.readouterr().out
    content = (tmp_path / ".env").read_text(encoding="utf-8")
    secret = content.splitlines()[-1].split("=", 1)[1]
    assert GENERATED_SECRETS[-1] in out
    assert secret not in out
