"""Keyward exception hierarchy.

Error semantics carry the security posture: `AkeylessUnreachableError` exists as
a distinct type because the broker must FAIL CLOSED on it — callers are never
allowed to catch it and fall back to cached or standing credentials.
"""


class KeywardError(Exception):
    """Base for all Keyward errors."""


class ConfigError(KeywardError):
    """Configuration is missing or inconsistent."""


class AuthenticationError(KeywardError):
    """Akeyless rejected the identity (bad key, expired uid token, no role)."""


class AkeylessUnreachableError(KeywardError):
    """Akeyless/Gateway cannot be reached. Privileged operations must fail closed."""


class TargetNotFoundError(KeywardError):
    """The requested target_ref has no configured dynamic-secret mapping."""


class CredentialFetchError(KeywardError):
    """Akeyless responded, but the credential payload was unusable."""


class RevocationError(KeywardError):
    """A break-glass revocation could not be completed platform-side."""


class AuditWriteError(KeywardError):
    """An audit entry could not be appended. Execution must not proceed (D5.2)."""


class PolicyDeniedError(KeywardError):
    """The policy engine denied the request. Default-deny; deny always wins."""
