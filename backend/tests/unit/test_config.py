import pytest
from pydantic import SecretStr, ValidationError

from app.core.config import Settings


def make_settings(password: str = "pw", *, production: bool = False) -> Settings:
    return Settings(
        environment="production" if production else "test",
        postgres_host="db",
        postgres_user="user",
        postgres_password=SecretStr(password),
        postgres_db="ledger",
        jwt_secret=SecretStr("s" * 32),
    )


def test_password_with_special_characters_survives_the_url() -> None:
    url = make_settings("p@ss/w:rd").database_url

    assert url.password == "p@ss/w:rd"
    assert url.host == "db"


def test_password_is_hidden_when_settings_are_printed() -> None:
    assert "hunter2" not in repr(make_settings("hunter2"))


def test_missing_settings_stop_startup(monkeypatch: pytest.MonkeyPatch) -> None:
    for name in ("POSTGRES_HOST", "JWT_SECRET"):
        monkeypatch.delenv(name)

    with pytest.raises(ValidationError):
        Settings()


def test_local_secrets_are_refused_in_production() -> None:
    make_settings("a real password", production=True)
    make_settings("local-dev-only")
    with pytest.raises(ValidationError, match="local development value"):
        make_settings("local-dev-only", production=True)
