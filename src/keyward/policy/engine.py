"""Default-deny policy engine (SPEC-ADDENDUM D2 minimal scope).

Semantics: a request is allowed only if at least one allow rule matches AND no
deny rule matches AND the matched allow's justification requirement is met.
Everything else is denied. Rate limits, time windows, and approval webhooks
are roadmap. This engine is a guardrail on top of Akeyless RBAC, never a
replacement for it.
"""

from dataclasses import dataclass
from pathlib import Path
from typing import Any

import yaml

from keyward.errors import ConfigError

_EFFECTS = ("allow", "deny")
_RULE_KEYS = {"identity", "target", "operation", "effect", "require_justification"}


@dataclass(frozen=True)
class PolicyRule:
    identity: str
    target: str
    operation: str
    effect: str
    require_justification: bool = False

    def __post_init__(self) -> None:
        if self.effect not in _EFFECTS:
            raise ConfigError(f"invalid policy effect {self.effect!r}; must be one of {_EFFECTS}")

    def matches(self, identity: str, target: str, operation: str) -> bool:
        return (
            self.identity in ("*", identity)
            and self.target in ("*", target)
            and self.operation in ("*", operation)
        )


@dataclass(frozen=True)
class PolicyDecision:
    allowed: bool
    reason: str


class PolicyEngine:
    def __init__(self, rules: list[PolicyRule]) -> None:
        self._rules = list(rules)

    def decide(
        self,
        identity: str,
        target: str,
        operation: str,
        justification: str | None = None,
    ) -> PolicyDecision:
        matching = [r for r in self._rules if r.matches(identity, target, operation)]
        if any(r.effect == "deny" for r in matching):
            return PolicyDecision(
                allowed=False,
                reason=f"deny rule matched for ({identity}, {target}, {operation})",
            )
        allows = [r for r in matching if r.effect == "allow"]
        if not allows:
            return PolicyDecision(
                allowed=False,
                reason=(
                    f"default deny: no matching allow rule for ({identity}, {target}, {operation})"
                ),
            )
        satisfied = [r for r in allows if not r.require_justification or justification]
        if not satisfied:
            return PolicyDecision(
                allowed=False,
                reason=f"justification required for ({identity}, {target}, {operation})",
            )
        return PolicyDecision(allowed=True, reason="allow rule matched")

    @classmethod
    def from_yaml(cls, path: Path) -> "PolicyEngine":
        try:
            data: Any = yaml.safe_load(path.read_text(encoding="utf-8"))
        except yaml.YAMLError as exc:
            raise ConfigError(f"policy file {path} is not valid YAML: {exc}") from exc
        if not isinstance(data, dict) or not isinstance(data.get("rules"), list):
            raise ConfigError(f"policy file {path} must contain a top-level 'rules' list")
        rules: list[PolicyRule] = []
        for index, raw in enumerate(data["rules"]):
            if not isinstance(raw, dict):
                raise ConfigError(
                    f"policy rule #{index} must be a mapping, got {type(raw).__name__}"
                )
            unknown = set(raw) - _RULE_KEYS
            if unknown:
                raise ConfigError(f"policy rule #{index} has unknown keys: {sorted(unknown)}")
            missing = {"identity", "target", "operation", "effect"} - set(raw)
            if missing:
                raise ConfigError(f"policy rule #{index} is missing keys: {sorted(missing)}")
            rules.append(PolicyRule(**raw))
        return cls(rules=rules)
