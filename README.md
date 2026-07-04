# Keyward

**A secretless credential broker for AI agents, backed by [Akeyless](https://www.akeyless.io/). Credentials are used, never seen.**

Keyward gives an autonomous agent an ephemeral, revocable, least privilege identity. Credentials are minted just in time by Akeyless as disposable database users, used on the agent's behalf, and never enter the LLM's context, logs, or output. Every decision and every credential use lands in a tamper evident, Ed25519 signed audit chain you can verify offline.

```
Agent host (LLM app)
   |
   |  capability call: "run this query"  (never "give me the password")
   v
Keyward AgentSession ── policy (default deny) ── audit chain (signed, hash linked)
   |
   |  broker: fetch lease / revoke
   v
Akeyless Gateway (self hosted, holds the target credential)
   |
   |  CREATE USER tmp_* ...; revoked at TTL
   v
PostgreSQL target
```

## What it guarantees

- **No standing credentials.** The agent's only durable identity is platform issued (Kubernetes ServiceAccount in cluster, a scoped API key elsewhere). Database credentials live for minutes and revoke themselves.
- **Secrets never reach the model.** The capability surface returns rows, never credentials. Enforced by type (every secret field redacts itself) and by leak scan tests that grep produced artifacts for planted sentinel secrets.
- **Default deny, deny wins.** A request executes only if an allow rule matches, no deny rule matches, and the audit entry was written. Every decision, allowed or denied, is recorded.
- **Fail closed, twice.** Akeyless unreachable: no credential, no stale cache fallback. Audit chain unwritable: nothing executes. If it cannot be written down, it does not happen.
- **Offline verifiable audit.** `keyward-verify chain.jsonl` recomputes the hash chain and signatures and names the first broken entry. One flipped byte fails the exit code.
- **Break glass.** An operator kills a live session's leases platform side; the temp user disappears from the database itself, mid TTL.

## Quickstart

Requires an Akeyless account (free tier works), Docker, and Python 3.11+ with [uv](https://docs.astral.sh/uv/).

```bash
git clone https://github.com/Lyro-ty/keyward && cd keyward
# 1. Follow docs/onboarding-runbook.md chapter 1: gateway + postgres via
#    deploy/docker-compose, a database target, and a dynamic secret producer.
# 2. Put your agent identity in .env (see .env.example).
uv sync
uv run python examples/reference_agent/agent.py
```

Expected output: the agent prints its identity, a `tmp_*` lease with an expiry, and query results. No password appears anywhere. Then try the other two demo beats in [docs/demo-script.md](docs/demo-script.md): catch a tampered audit chain and break glass a live session.

## Documentation

| Doc | What it covers |
|---|---|
| [Onboarding runbook](docs/onboarding-runbook.md) | Zero to working: compose stack, then Kubernetes pod identity with zero stored secrets |
| [Troubleshooting](docs/troubleshooting.md) | Every real error hit while building this, symptom to fix |
| [Solution design](docs/solution-design.md) | The customer scenario this architecture answers |
| [Threat model](docs/threat-model.md) | STRIDE table plus the three honest limitations |
| [Hardening checklist](docs/hardening-checklist.md) | The gap between demo and production |
| [Verified API shapes](docs/akeyless-verified.md) | Every Akeyless call used, doc verified or observed live |
| [Demo script](docs/demo-script.md) | The 3 minute demo, beat by beat |

## How Keyward relates to Akeyless

Akeyless provides the platform: dynamic secrets, machine identity, RBAC, server side audit, and **Agentic Runtime Authority**, which governs agents from the platform side. Keyward is an open source, client side complement and reference implementation, not a competitor:

- An agent local, default deny policy gate: a second, independently operated control layer.
- A client side audit chain, independently verifiable offline, with no trust in any SaaS required.
- The two audit trails correlate entry for entry via Akeyless request IDs.

Keyward is not a secrets store, not a replacement for Akeyless RBAC, and not affiliated with Akeyless.

## Scope and roadmap

**v1:** PostgreSQL target, API key and Universal Identity auth, minimal policy engine, audit chain + offline verifier.
**Roadmap:** KubernetesAuthProvider (the ops path works today; see runbook chapter 2), AWS and HTTP targets, rate limits and time windows, MCP server (execute on behalf tools only, never a raw credential tool), cosign signed releases + SBOM.

## License

Apache-2.0. See [LICENSE](LICENSE) and [NOTICE](NOTICE).
