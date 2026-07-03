"""Config must fail fast on missing/inconsistent values and redact secrets."""

from pathlib import Path

import pytest
from pydantic import ValidationError

from keyward.config import AuthType, load_settings


@pytest.fixture(autouse=True)
def isolated_env(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    """No ambient KEYWARD_* vars and no real .env file can reach these tests."""
    monkeypatch.chdir(tmp_path)
    for var in ("ACCESS_ID", "ACCESS_KEY", "UID_TOKEN", "AUTH_TYPE", "GATEWAY_URL"):
        monkeypatch.delenv(f"KEYWARD_{var}", raising=False)


def test_api_key_auth_loads_from_env(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("KEYWARD_ACCESS_ID", "p-test123")
    monkeypatch.setenv("KEYWARD_ACCESS_KEY", "SENTINEL-access-key-9b2e")
    settings = load_settings()
    assert settings.auth_type is AuthType.API_KEY
    assert settings.access_id == "p-test123"


def test_missing_access_id_fails_fast() -> None:
    with pytest.raises(ValidationError):
        load_settings()


def test_api_key_auth_requires_access_key(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("KEYWARD_ACCESS_ID", "p-test123")
    with pytest.raises(ValidationError, match="KEYWARD_ACCESS_KEY"):
        load_settings()


def test_uid_auth_requires_uid_token(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("KEYWARD_ACCESS_ID", "p-test123")
    monkeypatch.setenv("KEYWARD_AUTH_TYPE", "universal_identity")
    with pytest.raises(ValidationError, match="KEYWARD_UID_TOKEN"):
        load_settings()


def test_unknown_env_keys_are_rejected(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("KEYWARD_ACCESS_ID", "p-test123")
    monkeypatch.setenv("KEYWARD_ACCESS_KEY", "k")
    monkeypatch.setenv("KEYWARD_TYPO_FIELD", "oops")
    with pytest.raises(ValueError, match="KEYWARD_TYPO_FIELD"):
        load_settings()


def test_secrets_redacted_in_repr(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("KEYWARD_ACCESS_ID", "p-test123")
    monkeypatch.setenv("KEYWARD_ACCESS_KEY", "SENTINEL-access-key-9b2e")
    settings = load_settings()
    assert "SENTINEL-access-key-9b2e" not in repr(settings)
    assert "SENTINEL-access-key-9b2e" not in settings.model_dump_json()


def test_empty_env_values_fall_back_to_defaults(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("KEYWARD_ACCESS_ID", "p-test123")
    monkeypatch.setenv("KEYWARD_ACCESS_KEY", "k")
    monkeypatch.setenv("KEYWARD_AUTH_TYPE", "")
    monkeypatch.setenv("KEYWARD_GATEWAY_URL", "")
    settings = load_settings()
    assert settings.auth_type is AuthType.API_KEY
    assert settings.gateway_url is None
