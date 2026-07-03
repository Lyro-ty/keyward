# Keyward

**A secretless identity and credential broker for AI agents, backed by [Akeyless](https://www.akeyless.io/).**

Keyward gives an autonomous agent an ephemeral, revocable, least-privilege identity. Credentials are minted just-in-time by Akeyless, used on the agent's behalf, and never enter the LLM's context. Every credential use is recorded in a tamper-evident, Ed25519-signed audit chain you can verify offline.

> **Status: pre-alpha scaffold.** The core loop, audit chain, and docs are being built milestone by milestone. Nothing here is production-ready yet.

## How Keyward relates to Akeyless

Akeyless **Agentic Runtime Authority** governs agents from the platform side: the Gateway brokers secretless access, enforces intent-aware policy, and keeps a prompt-linked audit trail. Keyward is the **open-source, client-side complement**:

- An agent-local, default-deny policy guardrail — a second, independently operated control layer.
- A client-side audit chain (SHA-256 hash-linked, Ed25519-signed) that is independently verifiable offline, with no trust in any SaaS required — and correlates entry-for-entry with Akeyless server-side audit logs via request IDs.
- Apache-2.0, `docker compose up` today.

Keyward is **not** a secrets store, not a replacement for Akeyless RBAC, and not affiliated with Akeyless.

## v1 scope

- **Targets:** PostgreSQL (AWS and HTTP providers are roadmap).
- **Auth:** Akeyless API key and Universal Identity (Kubernetes ServiceAccount auth is roadmap; the interfaces are shaped for it).
- **Policy:** default-deny allow-list with justification capture (rate limits and time windows are roadmap).
- **Audit:** signed hash-linked chain plus the `keyward-verify` offline verifier.

## License

Apache-2.0. See [LICENSE](LICENSE) and [NOTICE](NOTICE).
