"""CredentialBroker contract: JIT fetch, session+target cache, fail closed, revoke."""

from datetime import UTC, datetime, timedelta

import pytest
from pydantic import SecretStr

from keyward.auth import AuthProvider
from keyward.broker import CredentialBroker
from keyward.credentials import Token
from keyward.errors import (
    AkeylessUnreachableError,
    CredentialFetchError,
    RevocationError,
    TargetNotFoundError,
)
from tests.unit.fakes import SENTINEL_DB_PASSWORD, SENTINEL_T_TOKEN, FakeAkeylessClient

START = datetime(2026, 7, 3, 12, 0, 0, tzinfo=UTC)


class StaticAuth(AuthProvider):
    def __init__(self) -> None:
        self.token = Token(value=SecretStr(SENTINEL_T_TOKEN), expires_at=START + timedelta(hours=1))

    def authenticate(self) -> Token:
        return self.token

    def refresh(self) -> Token:
        return self.token

    def identity_descriptor(self) -> dict[str, str]:
        return {"type": "static-test", "access_id": "p-fake"}


class Clock:
    def __init__(self, now: datetime = START) -> None:
        self.current = now

    def advance(self, delta: timedelta) -> None:
        self.current += delta

    def __call__(self) -> datetime:
        return self.current


TARGETS = {"analytics-ro": "/keyward/pg-readonly"}


def make_broker(
    client: FakeAkeylessClient | None = None, clock: Clock | None = None
) -> tuple[CredentialBroker, FakeAkeylessClient, Clock]:
    clock = clock or Clock()
    client = client or FakeAkeylessClient(now=clock.current)
    broker = CredentialBroker(client=client, auth=StaticAuth(), targets=TARGETS, now=clock)
    return broker, client, clock


def test_fetch_parses_live_payload_shape() -> None:
    broker, _, _ = make_broker()
    cred = broker.fetch("session-1", "analytics-ro")
    assert cred.username.startswith("tmp_")
    assert cred.lease_id == cred.username  # live payload: id == user
    assert cred.ttl == timedelta(minutes=5)
    assert cred.password.get_secret_value() == SENTINEL_DB_PASSWORD
    assert cred.target_ref == "analytics-ro"


def test_fetch_reuses_cached_credential_for_same_session_and_target() -> None:
    broker, client, _ = make_broker()
    first = broker.fetch("session-1", "analytics-ro")
    second = broker.fetch("session-1", "analytics-ro")
    assert client.mint_count == 1
    assert first.username == second.username


def test_fetch_mints_separately_per_session() -> None:
    broker, client, _ = make_broker()
    a = broker.fetch("session-1", "analytics-ro")
    b = broker.fetch("session-2", "analytics-ro")
    assert client.mint_count == 2
    assert a.username != b.username


def test_fetch_refetches_when_cached_credential_nears_expiry() -> None:
    broker, client, clock = make_broker()
    broker.fetch("session-1", "analytics-ro")
    clock.advance(timedelta(minutes=4, seconds=45))  # inside the 30s expiry skew
    broker.fetch("session-1", "analytics-ro")
    assert client.mint_count == 2


def test_fetch_fails_closed_when_akeyless_unreachable() -> None:
    broker, client, _ = make_broker()
    client.unreachable = True
    with pytest.raises(AkeylessUnreachableError):
        broker.fetch("session-1", "analytics-ro")


def test_fetch_never_serves_stale_credential_when_unreachable() -> None:
    broker, client, clock = make_broker()
    broker.fetch("session-1", "analytics-ro")
    clock.advance(timedelta(minutes=10))  # cached credential fully expired
    client.unreachable = True
    with pytest.raises(AkeylessUnreachableError):
        broker.fetch("session-1", "analytics-ro")


def test_fetch_unknown_target_raises() -> None:
    broker, _, _ = make_broker()
    with pytest.raises(TargetNotFoundError, match="no-such-target"):
        broker.fetch("session-1", "no-such-target")


def test_fetch_unusable_payload_raises() -> None:
    broker, client, _ = make_broker()
    client.payload_override = {"user": "tmp_x", "ttl_in_minutes": "5"}  # no password
    with pytest.raises(CredentialFetchError):
        broker.fetch("session-1", "analytics-ro")


def test_revoke_session_revokes_platform_side_and_clears_cache() -> None:
    broker, client, _ = make_broker()
    cred = broker.fetch("session-1", "analytics-ro")
    broker.revoke_session("session-1")
    assert client.revoked == [("/keyward/pg-readonly", (cred.lease_id,))]
    broker.fetch("session-1", "analytics-ro")
    assert client.mint_count == 2  # cache was cleared, so this re-mints


def test_revoke_session_only_touches_that_session() -> None:
    broker, _, _ = make_broker()
    broker.fetch("session-1", "analytics-ro")
    kept = broker.fetch("session-2", "analytics-ro")
    broker.revoke_session("session-1")
    assert broker.fetch("session-2", "analytics-ro").username == kept.username


def test_revoke_failure_raises_but_still_clears_cache() -> None:
    broker, client, _ = make_broker()
    broker.fetch("session-1", "analytics-ro")
    client.unreachable = True
    with pytest.raises((RevocationError, AkeylessUnreachableError)):
        broker.revoke_session("session-1")
    client.unreachable = False
    broker.fetch("session-1", "analytics-ro")
    assert client.mint_count == 2  # local cache dropped despite platform failure


def test_broker_repr_never_leaks_secret_material() -> None:
    broker, _, _ = make_broker()
    broker.fetch("session-1", "analytics-ro")
    text = repr(vars(broker))
    assert SENTINEL_DB_PASSWORD not in text
    assert SENTINEL_T_TOKEN not in text
