"""API-key auth provider. Dev/local fallback — documented as non-production."""

from pydantic import SecretStr

from keyward.akeyless_client import AkeylessClient
from keyward.auth.base import AuthProvider
from keyward.credentials import Token


class ApiKeyAuthProvider(AuthProvider):
    def __init__(self, client: AkeylessClient, access_id: str, access_key: SecretStr) -> None:
        self._client = client
        self._access_id = access_id
        self._access_key = access_key
        self._token: Token | None = None

    def authenticate(self) -> Token:
        self._token = self._client.auth_api_key(
            self._access_id, self._access_key.get_secret_value()
        )
        return self._token

    def refresh(self) -> Token:
        if self._token is None or self._token.is_expired():
            return self.authenticate()
        return self._token

    def identity_descriptor(self) -> dict[str, str]:
        return {"type": "api_key", "access_id": self._access_id}
