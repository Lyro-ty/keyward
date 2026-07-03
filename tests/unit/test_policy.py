"""Policy engine contract: default deny, deny wins, justification capture."""

from pathlib import Path

import pytest

from keyward.errors import ConfigError
from keyward.policy import PolicyEngine, PolicyRule


def engine(*rules: PolicyRule) -> PolicyEngine:
    return PolicyEngine(rules=list(rules))


def allow(
    identity: str = "p-agent",
    target: str = "analytics-ro",
    operation: str = "query",
    require_justification: bool = False,
) -> PolicyRule:
    return PolicyRule(
        identity=identity,
        target=target,
        operation=operation,
        effect="allow",
        require_justification=require_justification,
    )


def test_empty_ruleset_denies_everything() -> None:
    decision = engine().decide("p-agent", "analytics-ro", "query")
    assert not decision.allowed
    assert "no matching allow rule" in decision.reason


def test_exact_allow_rule_permits() -> None:
    decision = engine(allow()).decide("p-agent", "analytics-ro", "query")
    assert decision.allowed


def test_non_matching_identity_denied() -> None:
    decision = engine(allow(identity="p-other")).decide("p-agent", "analytics-ro", "query")
    assert not decision.allowed


def test_wildcards_match() -> None:
    rule = allow(identity="*", target="analytics-ro", operation="*")
    assert engine(rule).decide("p-anyone", "analytics-ro", "query").allowed
    assert not engine(rule).decide("p-anyone", "prod-rw", "query").allowed


def test_deny_always_wins_over_allow() -> None:
    deny_rule = PolicyRule(identity="p-agent", target="analytics-ro", operation="*", effect="deny")
    decision = engine(allow(), deny_rule).decide("p-agent", "analytics-ro", "query")
    assert not decision.allowed
    assert "deny rule" in decision.reason


def test_justification_required_denies_without_one() -> None:
    rule = allow(require_justification=True)
    assert not engine(rule).decide("p-agent", "analytics-ro", "query").allowed
    granted = engine(rule).decide("p-agent", "analytics-ro", "query", justification="ticket-42")
    assert granted.allowed


def test_yaml_roundtrip(tmp_path: Path) -> None:
    policy_file = tmp_path / "policy.yaml"
    policy_file.write_text(
        """
version: 1
rules:
  - identity: "p-agent"
    target: "analytics-ro"
    operation: "query"
    effect: allow
    require_justification: true
"""
    )
    loaded = PolicyEngine.from_yaml(policy_file)
    assert loaded.decide("p-agent", "analytics-ro", "query", justification="j").allowed
    assert not loaded.decide("p-agent", "analytics-ro", "drop").allowed


def test_invalid_effect_fails_fast(tmp_path: Path) -> None:
    policy_file = tmp_path / "policy.yaml"
    policy_file.write_text(
        """
version: 1
rules:
  - identity: "*"
    target: "*"
    operation: "*"
    effect: permit
"""
    )
    with pytest.raises(ConfigError):
        PolicyEngine.from_yaml(policy_file)
