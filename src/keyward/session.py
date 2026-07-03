"""AgentSession: binds identity, policy, broker, and audit into one guarded path.

Execution order is the security control (D5.2 fail-closed audit guard):

    policy decide -> AUDIT decision -> (deny? stop) -> mint -> AUDIT lease
    -> execute -> AUDIT result

Every AUDIT step raises AuditWriteError if the entry cannot be persisted, and
each one happens BEFORE the action it authorizes becomes irreversible. If the
chain is unwritable, no policy passes, no credential is minted, and nothing
executes. There is deliberately no try/except around the appends.
"""

from typing import Any, Protocol

from keyward.auth.base import AuthProvider
from keyward.broker import CredentialBroker
from keyward.errors import PolicyDeniedError, TargetNotFoundError
from keyward.policy import PolicyEngine
from keyward.providers.base import ExecutionRequest, ExecutionResult, TargetProvider


class AuditSink(Protocol):
    """The append contract AgentSession requires (satisfied by AuditChain)."""

    def append(self, event: str, **fields: Any) -> dict[str, Any]: ...


class AgentSession:
    def __init__(
        self,
        session_id: str,
        auth: AuthProvider,
        broker: CredentialBroker,
        policy: PolicyEngine,
        chain: AuditSink,
        providers: dict[str, TargetProvider],
    ) -> None:
        self._session_id = session_id
        self._auth = auth
        self._broker = broker
        self._policy = policy
        self._chain = chain
        self._providers = dict(providers)

    def run(
        self,
        target: str,
        operation: str,
        arguments: dict[str, Any],
        justification: str | None = None,
    ) -> ExecutionResult:
        identity = self._auth.identity_descriptor().get("access_id", "unknown")
        decision = self._policy.decide(identity, target, operation, justification)
        self._chain.append(
            "policy.decision",
            target=target,
            operation=operation,
            policy_decision="allow" if decision.allowed else "deny",
            reason=decision.reason,
            justification=justification,
        )
        if not decision.allowed:
            raise PolicyDeniedError(decision.reason)

        provider = self._providers.get(target)
        if provider is None:
            raise TargetNotFoundError(f"no provider registered for target {target!r}")

        credential = self._broker.fetch(self._session_id, target)
        self._chain.append("credential.fetch", target=target, lease_id=credential.lease_id)

        result = provider.execute(
            credential, ExecutionRequest(operation=operation, arguments=arguments)
        )
        self._chain.append(
            "capability.execute",
            target=target,
            operation=operation,
            result="success" if result.success else "error",
        )
        return result

    def revoke(self) -> None:
        """Break-glass: revoke all of this session's leases, then audit it."""
        self._broker.revoke_session(self._session_id)
        self._chain.append("revoke", result="success")
