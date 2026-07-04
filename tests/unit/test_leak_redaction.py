"""Leak-scan seed tests: secret material must never survive repr/str/JSON dumps.

These are the M0 seed of the security invariant "secrets live in memory only,
never in logs or artifacts" (see docs/threat-model.md). Later milestones extend
this to scanning audit chains and demo output for the same sentinel values.
"""

from datetime import UTC, datetime, timedelta

from pydantic import SecretStr

from keyward.credentials import EphemeralCredential, Token

SENTINEL_TOKEN = "t-SENTINEL-token-material-8d1f"
SENTINEL_PASSWORD = "SENTINEL-pg-password-3c7a"


def make_credential(password: str = SENTINEL_PASSWORD) -> EphemeralCredential:
    return EphemeralCredential(
        target_ref="analytics-ro",
        username="tmp_p-abc123",
        password=SecretStr(password),
        lease_id="lease/xyz",
        ttl=timedelta(minutes=5),
        issued_at=datetime.now(UTC),
    )


def test_token_never_leaks_in_text_forms() -> None:
    token = Token(value=SecretStr(SENTINEL_TOKEN))
    for text in (repr(token), str(token), token.model_dump_json()):
        assert SENTINEL_TOKEN not in text


def test_token_value_requires_explicit_reveal() -> None:
    token = Token(value=SecretStr(SENTINEL_TOKEN))
    assert token.value.get_secret_value() == SENTINEL_TOKEN


def test_credential_password_never_leaks_in_text_forms() -> None:
    cred = make_credential()
    for text in (repr(cred), str(cred), cred.model_dump_json()):
        assert SENTINEL_PASSWORD not in text


def test_credential_nonsecret_fields_remain_auditable() -> None:
    cred = make_credential()
    dump = cred.model_dump_json()
    assert "tmp_p-abc123" in dump
    assert "lease/xyz" in dump


def test_token_expiry_honors_skew() -> None:
    now = datetime.now(UTC)
    token = Token(value=SecretStr(SENTINEL_TOKEN), expires_at=now + timedelta(seconds=10))
    assert token.is_expired(now=now)  # inside the 30s refresh skew
    fresh = Token(value=SecretStr(SENTINEL_TOKEN), expires_at=now + timedelta(minutes=10))
    assert not fresh.is_expired(now=now)
    assert not Token(value=SecretStr(SENTINEL_TOKEN)).is_expired(now=now)
