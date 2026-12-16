import pytest
from pydantic import ValidationError
from sqlalchemy import make_url

from hub_common.db import DatabaseSettings


@pytest.fixture(autouse=True)
def clean_database_environment(monkeypatch: pytest.MonkeyPatch) -> None:
    for field in DatabaseSettings.model_fields:
        monkeypatch.delenv(f"HUB_DB_{field.upper()}", raising=False)


def make_settings(password: str) -> DatabaseSettings:
    return DatabaseSettings(host="db", name="hub", user="core_svc", password=password)


def test_reads_settings_from_prefixed_environment(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("HUB_DB_HOST", "db")
    monkeypatch.setenv("HUB_DB_NAME", "hub")
    monkeypatch.setenv("HUB_DB_USER", "core_svc")
    monkeypatch.setenv("HUB_DB_PASSWORD", "pw")

    settings = DatabaseSettings()

    assert (settings.host, settings.port, settings.user) == ("db", 5432, "core_svc")


def test_missing_required_setting_raises_validation_error() -> None:
    with pytest.raises(ValidationError, match="password"):
        DatabaseSettings(host="db", name="hub", user="core_svc")


def test_url_targets_postgres_through_asyncpg() -> None:
    url = make_settings(password="pw").url

    assert url.drivername == "postgresql+asyncpg"
    assert (url.host, url.port, url.database, url.username) == ("db", 5432, "hub", "core_svc")


def test_url_survives_special_characters_in_password() -> None:
    url = make_settings(password="p@ss/w:rd'").url

    assert make_url(url.render_as_string(hide_password=False)).password == "p@ss/w:rd'"


def test_password_is_not_leaked_by_repr() -> None:
    settings = make_settings(password="top-secret")

    assert "top-secret" not in repr(settings)
    assert "top-secret" not in str(settings.url)
