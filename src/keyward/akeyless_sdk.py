"""SDK-backed implementation of the AkeylessClient protocol.

Every call shape here is verified against the live SDK/docs — see
docs/akeyless-verified.md. Notable choices:
- Break-glass revocation uses dynamic-secret-tmp-creds-delete; the
  similarly named revoke-creds endpoint is unusable through the SDK
  (it sends an empty request body) and revokes tokens, not temp users.
- All transport failures map to AkeylessUnreachableError so the broker
  fails closed; 401/403 map to AuthenticationError.
"""

from collections.abc import Callable
from datetime import UTC, datetime, timedelta
from typing import Any

import akeyless
import urllib3
from akeyless.rest import ApiException
from pydantic import SecretStr

from keyward.credentials import Token
from keyward.errors import AkeylessUnreachableError, AuthenticationError, KeywardError

# If the SDK gives us no parseable expiration, assume the platform-default
# 60m t-token and refresh early rather than risk riding a dead token.
FALLBACK_TOKEN_TTL = timedelta(minutes=50)


def gateway_api_host(gateway_url: str) -> str:
    """New-architecture Gateway serves REST v2 at /api/v2 on its single port."""
    base = gateway_url.rstrip("/")
    return base if base.endswith("/api/v2") else f"{base}/api/v2"


class SdkAkeylessClient:
    def __init__(self, host: str) -> None:
        configuration = akeyless.Configuration(host=host)
        self._api = akeyless.V2Api(akeyless.ApiClient(configuration))

    def auth_api_key(self, access_id: str, access_key: str) -> Token:
        body = akeyless.Auth(access_id=access_id, access_key=access_key)
        return self._auth(body)

    def auth_uid(self, access_id: str, uid_token: str) -> Token:
        body = akeyless.Auth(
            access_type="universal_identity", access_id=access_id, uid_token=uid_token
        )
        return self._auth(body)

    def get_dynamic_secret_value(self, path: str, token: Token) -> dict[str, str]:
        body = akeyless.DynamicSecretGetValue(name=path, token=token.value.get_secret_value())
        result = self._call(self._api.dynamic_secret_get_value, body)
        return {str(k): str(v) for k, v in dict(result).items()}

    def revoke_dynamic_secret(self, path: str, lease_ids: tuple[str, ...], token: Token) -> None:
        for lease_id in lease_ids:
            body = akeyless.DynamicSecretTmpCredsDelete(
                name=path,
                tmp_creds_id=lease_id,
                token=token.value.get_secret_value(),
            )
            self._call(self._api.dynamic_secret_tmp_creds_delete, body)

    def _auth(self, body: object) -> Token:
        result = self._call(self._api.auth, body)
        return Token(
            value=SecretStr(result.token),
            expires_at=self._expires_at(getattr(result, "expiration", None)),
        )

    def _expires_at(self, raw: object) -> datetime:
        now = datetime.now(UTC)
        if isinstance(raw, int | float) and raw > 0:
            return datetime.fromtimestamp(float(raw), tz=UTC)
        if isinstance(raw, str):
            try:
                parsed = datetime.fromisoformat(raw)
                return parsed if parsed.tzinfo else parsed.replace(tzinfo=UTC)
            except ValueError:
                pass
        return now + FALLBACK_TOKEN_TTL

    def _call(self, method: "Callable[[Any], Any]", body: object) -> "Any":
        try:
            return method(body)
        except ApiException as exc:
            if exc.status in (401, 403):
                raise AuthenticationError(
                    f"akeyless rejected the request ({exc.status}): {exc.reason}"
                ) from exc
            raise KeywardError(f"akeyless api error {exc.status}: {exc.reason}") from exc
        except (urllib3.exceptions.HTTPError, OSError) as exc:
            raise AkeylessUnreachableError(f"cannot reach akeyless: {exc}") from exc
