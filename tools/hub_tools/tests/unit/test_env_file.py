from pathlib import Path

import pytest

from hub_tools.env_file import ensure_env_file, main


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
    assert (tmp_path / ".env").read_text(encoding="utf-8") == "HUB_DB_NAME=hub\n"
