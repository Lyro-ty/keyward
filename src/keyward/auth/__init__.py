"""Auth providers: exchange a platform identity for a short-lived Akeyless t-token."""

from keyward.auth.apikey import ApiKeyAuthProvider
from keyward.auth.base import AuthProvider
from keyward.auth.uid import UniversalIdentityAuthProvider

__all__ = ["ApiKeyAuthProvider", "AuthProvider", "UniversalIdentityAuthProvider"]
