"""Keyward: secretless identity and credential broker for AI agents, backed by Akeyless.

Keyward brokers just-in-time, least-privilege credentials from Akeyless on an
agent's behalf. Secrets are used, never seen: raw credential material never
enters an LLM context, never touches disk, and never appears in logs or the
audit chain.
"""

__version__ = "0.1.0"
