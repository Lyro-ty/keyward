"""Target providers: execute operations on a target using an ephemeral credential.

Third-party providers register via the ``keyward.providers`` entry-point group
(wired up in M1 alongside PostgresProvider).
"""

from keyward.providers.base import ExecutionRequest, ExecutionResult, TargetProvider

__all__ = ["ExecutionRequest", "ExecutionResult", "TargetProvider"]
