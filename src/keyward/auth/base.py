"""AuthProvider abstract base.

v1 implementations (M1): ApiKeyAuthProvider, UniversalIdentityAuthProvider.
KubernetesAuthProvider (projected ServiceAccount token, Gateway-validated) is
roadmap; this surface is shaped so it drops in without interface changes —
``identity_descriptor()`` already carries provider-specific identity fields.
"""

from abc import ABC, abstractmethod

from keyward.credentials import Token


class AuthProvider(ABC):
    """Exchanges a bootstrap identity for an Akeyless t-token.

    Contract for all implementations:
    - The t-token lives in memory only; never written to disk or logs.
    - ``identity_descriptor()`` must never contain secret material — its
      output is recorded verbatim in the audit chain.
    """

    @abstractmethod
    def authenticate(self) -> Token:
        """Perform initial authentication and return a fresh t-token."""

    @abstractmethod
    def refresh(self) -> Token:
        """Return a valid t-token, re-authenticating if the current one is near expiry."""

    @abstractmethod
    def identity_descriptor(self) -> dict[str, str]:
        """Describe who this identity is (type, access_id, ...) for audit entries."""
