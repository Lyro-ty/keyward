"""TargetProvider abstract base.

v1 implementation (M1): PostgresProvider. AwsProvider and HttpProvider are
roadmap (SPEC-ADDENDUM D2).
"""

from abc import ABC, abstractmethod
from typing import Any

from pydantic import BaseModel, ConfigDict

from keyward.credentials import EphemeralCredential


class ExecutionRequest(BaseModel):
    """A single capability invocation, e.g. operation="query", arguments={"sql": ...}."""

    model_config = ConfigDict(frozen=True)

    operation: str
    arguments: dict[str, Any] = {}


class ExecutionResult(BaseModel):
    """Outcome of an execution. Carries results only — never credential material."""

    model_config = ConfigDict(frozen=True)

    success: bool
    data: Any = None
    error: str | None = None


class TargetProvider(ABC):
    """Executes operations against a target on the agent's behalf.

    Contract for all implementations:
    - The credential is used to open a short-lived connection, then discarded;
      it is never returned to the caller and never appears in ExecutionResult.
    - Connections close immediately after use — no pooling of ephemeral users.
    """

    @abstractmethod
    def execute(
        self, credential: EphemeralCredential, request: ExecutionRequest
    ) -> ExecutionResult:
        """Run one operation with the ephemeral credential and return results only."""

    @abstractmethod
    def healthcheck(self) -> bool:
        """Report whether the target is reachable (no credential required)."""

    @abstractmethod
    def capabilities(self) -> tuple[str, ...]:
        """List operation names this provider supports (e.g. ("query",))."""
