"""Universal Identity auth provider (uToken exchange).

Token rotation (uid-rotate-token) is handled outside the process in v1; this
provider exchanges the current uToken for a t-token. Roadmap: in-process
auto-rotation.
"""

from pydantic import SecretStr

from keyward.akeyless_client import AkeylessClient
from keyward.auth.base import AuthProvider
from keyward.credentials import Token


class UniversalIdentityAuthProvider(AuthProvider):
    def __init__(self, client: AkeylessClient, access_id: str, uid_token: SecretStr) -> None:
        self._client = client
        self._access_id = access_id
        self._uid_token = uid_token
        self._token: Token | None = None

    def authenticate(self) -> Token:
        self._token = self._client.auth_uid(self._access_id, self._uid_token.get_secret_value())
        return self._token

    def refresh(self) -> Token:
        if self._token is None or self._token.is_expired():
            return self.authenticate()
        return self._token

    def identity_descriptor(self) -> dict[str, str]:
        return {"type": "universal_identity", "access_id": self._access_id}
