"""Configuration via pydantic-settings. Fails fast on missing or inconsistent values.

Secrets (access_key, uid_token) are SecretStr: redacted in repr and dumps.
Config comes from KEYWARD_* environment variables or a local .env file —
never from committed files (.env is gitignored; .env.example documents the shape).
"""

import os
from enum import StrEnum
from typing import Any, Self

from pydantic import SecretStr, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


class AuthType(StrEnum):
    API_KEY = "api_key"
    UNIVERSAL_IDENTITY = "universal_identity"


class KeywardSettings(BaseSettings):
    model_config = SettingsConfigDict(
        env_prefix="KEYWARD_",
        env_file=".env",
        extra="forbid",
        # An empty KEYWARD_* line in .env means "unset", not "empty value".
        env_ignore_empty=True,
    )

    # Akeyless SaaS API for auth; the self-hosted Gateway for dynamic secrets.
    akeyless_api_url: str = "https://api.akeyless.io"
    gateway_url: str | None = None

    auth_type: AuthType = AuthType.API_KEY
    access_id: str
    access_key: SecretStr | None = None
    uid_token: SecretStr | None = None

    @model_validator(mode="after")
    def _credentials_match_auth_type(self) -> Self:
        if self.auth_type is AuthType.API_KEY and self.access_key is None:
            raise ValueError("auth_type=api_key requires KEYWARD_ACCESS_KEY")
        if self.auth_type is AuthType.UNIVERSAL_IDENTITY and self.uid_token is None:
            raise ValueError("auth_type=universal_identity requires KEYWARD_UID_TOKEN")
        return self


def load_settings(**overrides: Any) -> KeywardSettings:
    """Load settings from the environment (and .env), raising on invalid config.

    Exists because static checkers cannot know that required fields like
    ``access_id`` are supplied by the environment at runtime.

    Also rejects unrecognized KEYWARD_* environment variables: pydantic-settings
    silently ignores them, which would turn a typo'd variable name into a
    confusing missing-field error (or worse, a silently ignored setting).
    """
    prefix = str(KeywardSettings.model_config.get("env_prefix", ""))
    known = {f"{prefix}{name}".upper() for name in KeywardSettings.model_fields}
    unknown = sorted(
        k for k in os.environ if k.upper().startswith(prefix) and k.upper() not in known
    )
    if unknown:
        raise ValueError(f"unrecognized environment variables (typo?): {', '.join(unknown)}")
    return KeywardSettings(**overrides)
