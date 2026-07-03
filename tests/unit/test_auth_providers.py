"""Auth provider contract: memory-only t-tokens, refresh semantics, audit-safe identity."""

from datetime import timedelta

import pytest
from pydantic import SecretStr

from keyward.auth import ApiKeyAuthProvider, UniversalIdentityAuthProvider
from keyward.errors import AuthenticationError
from tests.unit.fakes import SENTINEL_ACCESS_KEY, SENTINEL_T_TOKEN, FakeAkeylessClient


def make_api_key_provider(client: FakeAkeylessClient) -> ApiKeyAuthProvider:
    return ApiKeyAuthProvider(
        client=client, access_id="p-fake", access_key=SecretStr(SENTINEL_ACCESS_KEY)
    )


def test_api_key_authenticate_returns_token() -> None:
    client = FakeAkeylessClient()
    token = make_api_key_provider(client).authenticate()
    assert token.value.get_secret_value() == SENTINEL_T_TOKEN


def test_refresh_reuses_token_while_fresh() -> None:
    client = FakeAkeylessClient()
    provider = make_api_key_provider(client)
    provider.refresh()
    provider.refresh()
    assert client.auth_count == 1


def test_refresh_reauthenticates_near_expiry() -> None:
    client = FakeAkeylessClient()
    client.token_ttl = timedelta(seconds=10)  # inside the 30s skew from the start
    provider = make_api_key_provider(client)
    provider.refresh()
    provider.refresh()
    assert client.auth_count == 2


def test_auth_failure_raises() -> None:
    client = FakeAkeylessClient()
    client.reject_auth = True
    with pytest.raises(AuthenticationError):
        make_api_key_provider(client).authenticate()


def test_identity_descriptor_is_audit_safe() -> None:
    provider = make_api_key_provider(FakeAkeylessClient())
    descriptor = provider.identity_descriptor()
    assert descriptor["type"] == "api_key"
    assert descriptor["access_id"] == "p-fake"
    assert SENTINEL_ACCESS_KEY not in repr(descriptor)


def test_uid_provider_authenticates_and_describes_safely() -> None:
    client = FakeAkeylessClient()
    provider = UniversalIdentityAuthProvider(
        client=client, access_id="p-fake", uid_token=SecretStr("u-SENTINEL-uid-1a2b")
    )
    token = provider.authenticate()
    assert token.value.get_secret_value() == SENTINEL_T_TOKEN
    descriptor = provider.identity_descriptor()
    assert descriptor["type"] == "universal_identity"
    assert "u-SENTINEL-uid-1a2b" not in repr(descriptor)
