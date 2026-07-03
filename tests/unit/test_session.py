"""AgentSession: policy-gated, audited execution with the D5.2 fail-closed guard.

The load-bearing invariant: NO capability executes unless its audit entries can
be written. Audit failure at any point before execution blocks the execution.
"""

import json
from pathlib import Path
from typing import Any

import pytest
from pydantic import SecretStr

from keyward.audit import AuditChain, AuditWriteError, verify_chain_file
from keyward.auth import AuthProvider
from keyward.broker import CredentialBroker
from keyward.credentials import EphemeralCredential, Token
from keyward.errors import PolicyDeniedError
from keyward.policy import PolicyEngine, PolicyRule
from keyward.providers import ExecutionRequest, ExecutionResult, TargetProvider
from keyward.session import AgentSession
from tests.unit.fakes import SENTINEL_DB_PASSWORD, SENTINEL_T_TOKEN, FakeAkeylessClient


class StaticAuth(AuthProvider):
    def authenticate(self) -> Token:
        return Token(value=SecretStr(SENTINEL_T_TOKEN))

    def refresh(self) -> Token:
        return self.authenticate()

    def identity_descriptor(self) -> dict[str, str]:
        return {"type": "api_key", "access_id": "p-agent"}


class RecordingProvider(TargetProvider):
    def __init__(self) -> None:
        self.executed: list[ExecutionRequest] = []

    def execute(
        self, credential: EphemeralCredential, request: ExecutionRequest
    ) -> ExecutionResult:
        self.executed.append(request)
        return ExecutionResult(success=True, data=[{"ok": 1}])

    def healthcheck(self) -> bool:
        return True

    def capabilities(self) -> tuple[str, ...]:
        return ("query",)


ALLOW_QUERY = PolicyRule(
    identity="p-agent", target="analytics-ro", operation="query", effect="allow"
)


def make_session(
    tmp_path: Path, *rules: PolicyRule, chain: AuditChain | None = None
) -> tuple[AgentSession, FakeAkeylessClient, RecordingProvider, Path]:
    chain_path = tmp_path / "chain.jsonl"
    client = FakeAkeylessClient()
    auth = StaticAuth()
    broker = CredentialBroker(
        client=client, auth=auth, targets={"analytics-ro": "/keyward/pg-readonly"}
    )
    provider = RecordingProvider()
    chain = chain or AuditChain.open(
        path=chain_path, session_id="sess-1", identity=auth.identity_descriptor()
    )
    session = AgentSession(
        session_id="sess-1",
        auth=auth,
        broker=broker,
        policy=PolicyEngine(rules=list(rules)),
        chain=chain,
        providers={"analytics-ro": provider},
    )
    return session, client, provider, chain_path


def events(chain_path: Path) -> list[dict[str, Any]]:
    return [json.loads(line) for line in chain_path.read_text().splitlines()]


def test_default_deny_blocks_and_audits(tmp_path: Path) -> None:
    session, client, provider, chain_path = make_session(tmp_path)
    with pytest.raises(PolicyDeniedError):
        session.run("analytics-ro", "query", {"sql": "select 1"})
    assert provider.executed == []
    assert client.mint_count == 0  # denied before any credential was minted
    deny_entries = [e for e in events(chain_path) if e.get("policy_decision") == "deny"]
    assert len(deny_entries) == 1
    assert verify_chain_file(chain_path).ok


def test_allowed_run_executes_and_audits_full_trail(tmp_path: Path) -> None:
    session, _, provider, chain_path = make_session(tmp_path, ALLOW_QUERY)
    result = session.run("analytics-ro", "query", {"sql": "select 1"})
    assert result.success
    assert len(provider.executed) == 1
    trail = [e["event"] for e in events(chain_path)]
    assert trail == ["chain.genesis", "policy.decision", "credential.fetch", "capability.execute"]
    fetch_entry = events(chain_path)[2]
    assert fetch_entry["lease_id"].startswith("tmp_")
    assert verify_chain_file(chain_path).ok


def test_justification_is_captured_in_the_chain(tmp_path: Path) -> None:
    rule = PolicyRule(
        identity="p-agent",
        target="analytics-ro",
        operation="query",
        effect="allow",
        require_justification=True,
    )
    session, _, _, chain_path = make_session(tmp_path, rule)
    session.run("analytics-ro", "query", {"sql": "select 1"}, justification="ticket-42")
    decision_entry = events(chain_path)[1]
    assert decision_entry["justification"] == "ticket-42"


def test_audit_failure_blocks_execution_entirely(tmp_path: Path) -> None:
    """D5.2: unwritable audit -> no privileged action, no credential minted."""
    session, client, provider, chain_path = make_session(tmp_path, ALLOW_QUERY)
    chain_path.chmod(0o400)
    try:
        with pytest.raises(AuditWriteError):
            session.run("analytics-ro", "query", {"sql": "select 1"})
    finally:
        chain_path.chmod(0o600)
    assert provider.executed == []
    assert client.mint_count == 0


def test_audit_failure_after_fetch_still_blocks_execution(tmp_path: Path) -> None:
    """If the credential.fetch entry cannot be written, execution must not happen."""

    class FailsOnSecondAppend:
        def __init__(self, inner: AuditChain) -> None:
            self._inner = inner
            self._appends = 0

        def append(self, event: str, **fields: Any) -> dict[str, Any]:
            self._appends += 1
            if self._appends >= 2:
                raise AuditWriteError("fake: disk full")
            return self._inner.append(event, **fields)

    chain_path = tmp_path / "chain.jsonl"
    real_chain = AuditChain.open(
        path=chain_path, session_id="sess-1", identity={"access_id": "p-agent"}
    )
    session, _, provider, _ = make_session(
        tmp_path,
        ALLOW_QUERY,
        chain=FailsOnSecondAppend(real_chain),  # type: ignore[arg-type]
    )
    with pytest.raises(AuditWriteError):
        session.run("analytics-ro", "query", {"sql": "select 1"})
    assert provider.executed == []


def test_chain_never_contains_secret_material(tmp_path: Path) -> None:
    session, _, _, chain_path = make_session(tmp_path, ALLOW_QUERY)
    session.run("analytics-ro", "query", {"sql": "select 1"})
    text = chain_path.read_text()
    assert SENTINEL_DB_PASSWORD not in text
    assert SENTINEL_T_TOKEN not in text
