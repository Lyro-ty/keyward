"""Shared fakes for unit tests.

FakeAkeylessClient implements the AkeylessClient protocol the broker and auth
providers depend on. It speaks the LIVE-CONFIRMED get-value payload shape
(docs/akeyless-verified.md): user/id/password/ttl_in_minutes.
"""

from datetime import UTC, datetime, timedelta

from pydantic import SecretStr

from keyward.credentials import Token
from keyward.errors import AkeylessUnreachableError, AuthenticationError

SENTINEL_DB_PASSWORD = "SENTINEL-minted-pw-5f2c"
SENTINEL_ACCESS_KEY = "SENTINEL-access-key-9b2e"
SENTINEL_T_TOKEN = "t-SENTINEL-token-8d1f"


class FakeAkeylessClient:
    def __init__(self, now: datetime | None = None) -> None:
        self.now = now or datetime.now(UTC)
        self.mint_count = 0
        self.auth_count = 0
        self.revoked: list[tuple[str, tuple[str, ...]]] = []
        self.unreachable = False
        self.reject_auth = False
        self.payload_override: dict[str, str] | None = None
        self.token_ttl = timedelta(minutes=60)

    def _check_reachable(self) -> None:
        if self.unreachable:
            raise AkeylessUnreachableError("fake: gateway unreachable")

    def auth_api_key(self, access_id: str, access_key: str) -> Token:
        self._check_reachable()
        if self.reject_auth:
            raise AuthenticationError(f"fake: access denied for {access_id}")
        self.auth_count += 1
        return Token(value=SecretStr(SENTINEL_T_TOKEN), expires_at=self.now + self.token_ttl)

    def auth_uid(self, access_id: str, uid_token: str) -> Token:
        self._check_reachable()
        if self.reject_auth:
            raise AuthenticationError(f"fake: access denied for {access_id}")
        self.auth_count += 1
        return Token(value=SecretStr(SENTINEL_T_TOKEN), expires_at=self.now + self.token_ttl)

    def get_dynamic_secret_value(self, path: str, token: Token) -> dict[str, str]:
        self._check_reachable()
        self.mint_count += 1
        if self.payload_override is not None:
            return dict(self.payload_override)
        user = f"tmp_keywardpg-read_p-fake_{self.mint_count:04d}"
        return {
            "id": user,
            "user": user,
            "password": SENTINEL_DB_PASSWORD,
            "ttl_in_minutes": "5",
        }

    def revoke_dynamic_secret(self, path: str, lease_ids: tuple[str, ...], token: Token) -> None:
        self._check_reachable()
        self.revoked.append((path, lease_ids))
