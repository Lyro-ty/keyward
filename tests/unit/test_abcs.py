"""The ABCs enforce their contract shape: abstract methods must be implemented."""

from datetime import UTC, datetime, timedelta

import pytest
from pydantic import SecretStr

from keyward.auth import AuthProvider
from keyward.credentials import EphemeralCredential, Token
from keyward.providers import ExecutionRequest, ExecutionResult, TargetProvider


def test_abcs_cannot_be_instantiated() -> None:
    with pytest.raises(TypeError):
        AuthProvider()  # type: ignore[abstract]
    with pytest.raises(TypeError):
        TargetProvider()  # type: ignore[abstract]


class NullAuthProvider(AuthProvider):
    def authenticate(self) -> Token:
        return Token(value=SecretStr("t-null"))

    def refresh(self) -> Token:
        return self.authenticate()

    def identity_descriptor(self) -> dict[str, str]:
        return {"type": "null", "access_id": "p-null"}


class EchoProvider(TargetProvider):
    def execute(
        self, credential: EphemeralCredential, request: ExecutionRequest
    ) -> ExecutionResult:
        return ExecutionResult(success=True, data={"operation": request.operation})

    def healthcheck(self) -> bool:
        return True

    def capabilities(self) -> tuple[str, ...]:
        return ("echo",)


def test_concrete_subclasses_satisfy_contracts() -> None:
    auth = NullAuthProvider()
    assert "access_id" in auth.identity_descriptor()

    provider = EchoProvider()
    credential = EphemeralCredential(
        target_ref="echo",
        username="tmp.u",
        password=SecretStr("p"),
        lease_id="l",
        ttl=timedelta(minutes=5),
        issued_at=datetime.now(UTC),
    )
    result = provider.execute(credential, ExecutionRequest(operation="echo"))
    assert result.success and result.data == {"operation": "echo"}
