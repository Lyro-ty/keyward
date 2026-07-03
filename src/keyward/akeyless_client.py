"""Client protocol for the subset of Akeyless we consume.

The broker and auth providers depend on this Protocol, not on the akeyless SDK,
so unit tests run against a fake and the SDK stays quarantined in one module
(`keyward.akeyless_sdk`). Implementations must translate transport failures to
AkeylessUnreachableError and identity rejections to AuthenticationError —
callers rely on those types to fail closed.
"""

from typing import Protocol

from keyward.credentials import Token


class AkeylessClient(Protocol):
    def auth_api_key(self, access_id: str, access_key: str) -> Token: ...

    def auth_uid(self, access_id: str, uid_token: str) -> Token: ...

    def get_dynamic_secret_value(self, path: str, token: Token) -> dict[str, str]: ...

    def revoke_dynamic_secret(
        self, path: str, lease_ids: tuple[str, ...], token: Token
    ) -> None: ...
