"""CredentialBroker: JIT fetch, per-(session, target) lease cache, break-glass revoke.

Security posture encoded here:
- Cache is keyed by (session, target) so one session's revocation can never
  strand or expose another session's credential, and audit entries attribute
  every lease to exactly one session.
- Fail closed: a cache entry near expiry is treated as absent. If Akeyless is
  unreachable at that moment the fetch raises — there is no stale-credential
  fallback path to remove in review, because none exists.
- On revoke, the local cache is cleared BEFORE the platform call, so even a
  failed platform revocation leaves no locally usable credential behind.
"""

from collections.abc import Callable
from datetime import UTC, datetime, timedelta

from pydantic import SecretStr

from keyward.akeyless_client import AkeylessClient
from keyward.auth.base import AuthProvider
from keyward.credentials import EphemeralCredential
from keyward.errors import CredentialFetchError, RevocationError, TargetNotFoundError


def _utcnow() -> datetime:
    return datetime.now(UTC)


class CredentialBroker:
    def __init__(
        self,
        client: AkeylessClient,
        auth: AuthProvider,
        targets: dict[str, str],
        now: Callable[[], datetime] = _utcnow,
    ) -> None:
        self._client = client
        self._auth = auth
        self._targets = dict(targets)
        self._now = now
        self._cache: dict[tuple[str, str], EphemeralCredential] = {}

    def fetch(self, session_id: str, target_ref: str) -> EphemeralCredential:
        path = self._targets.get(target_ref)
        if path is None:
            raise TargetNotFoundError(f"no dynamic-secret mapping for target {target_ref!r}")
        key = (session_id, target_ref)
        cached = self._cache.get(key)
        if cached is not None and not cached.is_expired(self._now()):
            return cached
        token = self._auth.refresh()
        payload = self._client.get_dynamic_secret_value(path, token)
        credential = self._parse_payload(payload, target_ref)
        self._cache[key] = credential
        return credential

    def revoke_session(self, session_id: str) -> None:
        """Break-glass: drop the session's leases locally, then revoke platform-side."""
        revoked = {key: cred for key, cred in self._cache.items() if key[0] == session_id}
        for key in revoked:
            del self._cache[key]
        if not revoked:
            return
        leases_by_path: dict[str, list[str]] = {}
        for (_, target_ref), cred in revoked.items():
            leases_by_path.setdefault(self._targets[target_ref], []).append(cred.lease_id)
        token = self._auth.refresh()
        for path, lease_ids in leases_by_path.items():
            try:
                self._client.revoke_dynamic_secret(path, tuple(lease_ids), token)
            except Exception as exc:
                raise RevocationError(
                    f"platform revoke failed for session {session_id!r} on {path!r}; "
                    f"local cache already cleared: {exc}"
                ) from exc

    def _parse_payload(self, payload: dict[str, str], target_ref: str) -> EphemeralCredential:
        # Live-confirmed shape (docs/akeyless-verified.md): user/id/password/ttl_in_minutes.
        missing = [
            field for field in ("user", "password", "ttl_in_minutes") if field not in payload
        ]
        if missing:
            raise CredentialFetchError(
                f"dynamic-secret payload for {target_ref!r} is missing {missing}; "
                f"got keys {sorted(payload)}"
            )
        try:
            ttl = timedelta(minutes=int(payload["ttl_in_minutes"]))
        except ValueError as exc:
            raise CredentialFetchError(
                f"unparseable ttl_in_minutes {payload['ttl_in_minutes']!r} for {target_ref!r}"
            ) from exc
        return EphemeralCredential(
            target_ref=target_ref,
            username=payload["user"],
            password=SecretStr(payload["password"]),
            lease_id=payload.get("id", payload["user"]),
            ttl=ttl,
            issued_at=self._now(),
        )
