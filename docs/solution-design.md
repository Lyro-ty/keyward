# Solution Design: JIT Database Access for AI Agents

**Scenario.** A customer runs autonomous AI agents that answer analytics questions
against PostgreSQL. Today each agent carries a long lived database password in an
environment variable. Security has three demands before the agents scale up:

- No standing credentials anywhere in the agent stack.
- A complete, tamper evident record of every credential use.
- The ability to cut off a misbehaving agent in seconds, mid run.

## Requirements

| # | Requirement | Success criterion |
|---|---|---|
| R1 | Agents hold no long lived secrets | No credential in env, image, or config outlives a task |
| R2 | Least privilege per task | DB access is read only, scoped, and expires in minutes |
| R3 | Secrets never enter the model context | No LLM prompt, log, or trace ever contains a credential |
| R4 | Every use is auditable offline | An auditor can verify the record without trusting the operator |
| R5 | Instant revocation | Operator kills a live agent's access in under a minute |
| R6 | Unavailable security infra stops the agent | No fallback to cached or standing credentials |

## Architecture

```
Agent host (LLM app)
   |
   |  capability call: "run this query" (never "give me the password")
   v
Keyward AgentSession ── policy (default deny) ── audit chain (signed, hash linked)
   |
   |  broker: fetch lease / revoke
   v
Akeyless Gateway (self hosted, holds the target credential)
   |
   |  CREATE USER tmp_* ... VALID UNTIL ...; revoke at TTL
   v
PostgreSQL target
```

**Division of labor.** Akeyless provides the platform controls: dynamic secrets,
machine identity (Kubernetes auth for pods, TokenReview validated), RBAC, and server
side audit. Akeyless Agentic Runtime Authority governs agents from the platform side.
Keyward is the open source client side complement: an agent local default deny policy
gate, execute on behalf capability calls so raw credentials never reach the model, and
a client side audit chain that is independently verifiable offline with no trust in
any SaaS. The two audit trails correlate entry for entry through Akeyless request IDs.

## How each requirement is met

- **R1:** the agent's only identity is platform issued (Kubernetes ServiceAccount in
  cluster, scoped API key elsewhere). Database credentials are minted per task by the
  Gateway as `tmp_*` users and die at TTL. Demonstrated: lease minted, used, and gone
  from `pg_roles` within its 5 minute TTL with no cleanup code.
- **R2:** the dynamic secret producer grants CONNECT, USAGE, SELECT only. Demonstrated:
  INSERT as a tmp user fails with permission denied.
- **R3:** the broker fetches and uses the credential inside one process boundary; the
  capability surface returns rows, never credentials. Enforced by type (SecretStr
  redaction) and by leak scan tests that grep every produced artifact for sentinel
  secret material.
- **R4:** every policy decision, credential fetch, and execution appends a SHA-256
  hash linked, Ed25519 signed entry. `keyward-verify` recomputes the chain offline and
  names the first broken entry. Demonstrated: a single flipped byte is caught.
- **R5:** break glass: the operator enumerates and deletes live leases through the
  Gateway. Rehearsed: a lease killed with 4 minutes remaining on its clock, gone from
  the database in seconds.
- **R6:** fail closed twice over: Akeyless unreachable means no credential (no stale
  cache path exists in the code), and an unwritable audit chain blocks execution
  entirely. Both are covered by automated tests.

## What this design does not claim

Keyward does not prevent a prompt injected agent from misusing capabilities it
legitimately holds, such as exfiltrating the rows it is allowed to read. The policy
layer bounds the reachable surface; the audit chain records every action; the blast
radius is a read only, minutes long lease. See threat-model.md for the full statement.

## Operational runbook

Deployment, validation steps, and every error encountered while building this exact
stack: [onboarding-runbook.md](onboarding-runbook.md) and
[troubleshooting.md](troubleshooting.md).

**Status:** all six requirements demonstrated live against a real Gateway and
PostgreSQL target; R1 additionally proven on Kubernetes with zero stored secrets.
