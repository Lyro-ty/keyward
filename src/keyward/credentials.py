"""In-memory secret-bearing types.

Every field that carries secret material is a ``SecretStr`` so that ``repr()``,
``str()``, logging, and JSON serialization redact it by default. Reading the
raw value requires an explicit ``.get_secret_value()`` call, which keeps
accidental leaks greppable in review and testable in CI (see the leak-scan
tests). These objects must never be written to disk, logs, or the audit chain.
"""

from datetime import UTC, datetime, timedelta

from pydantic import BaseModel, ConfigDict, SecretStr

# Refresh before actual expiry so an in-flight call never rides a dying token.
EXPIRY_SKEW = timedelta(seconds=30)


class Token(BaseModel):
    """A short-lived Akeyless t-token. Held in memory only."""

    model_config = ConfigDict(frozen=True)

    value: SecretStr
    expires_at: datetime | None = None

    def is_expired(self, now: datetime | None = None) -> bool:
        if self.expires_at is None:
            return False
        now = now or datetime.now(UTC)
        return now >= self.expires_at - EXPIRY_SKEW


class EphemeralCredential(BaseModel):
    """A just-in-time credential minted by Akeyless (e.g. a tmp.* Postgres user).

    Mirrors the dynamic-secret retrieval payload (SPEC §10.4). ``lease_id`` is
    safe to audit; ``password`` is not.
    """

    model_config = ConfigDict(frozen=True)

    target_ref: str
    username: str
    password: SecretStr
    lease_id: str
    lease_duration: str
    lease_renewable: bool = False
    issued_at: datetime
