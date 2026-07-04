# Keyward Threat Model

**Scope:** the Keyward broker library, its audit chain, the reference agent, and the
Akeyless platform pieces it depends on (Gateway, dynamic secrets, auth methods).
**Method:** STRIDE per component, then the three risks we call out explicitly because
they are easy to overclaim (key custody, audit availability, prompt injection).

## Assets worth stealing

- The target database and its data.
- The gateway identity's access key (holds gateway admin power).
- The agent identity's access key (can mint short lived read only DB users).
- A live t-token or a live tmp_* credential.
- The audit chain's integrity (an attacker wants their actions unrecorded).

## STRIDE summary

| Threat | Scenario | Control in v1 | Status |
|---|---|---|---|
| Spoofing | Malicious pod authenticates as the agent | K8s auth method bound to ServiceAccount + namespace; TokenReview validation; proven by negative test | Built (ops chapter) |
| Spoofing | Stolen agent API key used elsewhere | Short t-token TTL; dedicated low privilege identity; rotate on suspicion | Built + procedure |
| Tampering | Audit chain edited after the fact | SHA-256 hash chain + Ed25519 signatures + offline verifier names first broken entry | Built + tested |
| Tampering | SQL injection through agent queries | Parameterized queries only; policy allow list gates operation; DB user is read only | Built |
| Repudiation | "That query was not my session" | One tmp_* user per (session, target); lease id in audit chain; server side sub_claims carry minting access_id | Built + observed live |
| Information disclosure | Secret leaks via logs, repr, traces | SecretStr on every secret field; leak scan tests with sentinel values; audit chain never carries secrets (tested) | Built + tested |
| Information disclosure | Prompt injected agent exfiltrates query results | NOT fully preventable by Keyward. Policy bounds which targets and operations are reachable; audit records everything. See "Prompt injection" below | Bounded, not prevented |
| Denial of service | Akeyless or Gateway down | Fail closed by design; agent stalls rather than degrades to stale credentials | Built + tested |
| Denial of service | Audit disk full or unwritable | Fail closed: no audit write, no execution (one guard, one test) | Built + tested |
| Elevation of privilege | Agent identity tries gateway management | Gateway allow list refuses (observed 401 NotAllowedForThisGateway); break glass is an operator power | Built + observed |
| Elevation of privilege | tmp_* user outlives its TTL when Gateway is down | Real gap: revocation is Gateway executed. Mitigation: VALID UNTIL in creation statements so Postgres also enforces expiry | Documented, on hardening checklist |
| Supply chain | Malicious dependency or tampered release | Pinned dependencies + lock file; gitleaks in CI; cosign signing and SBOM are roadmap | Partial |

## The three honest limitations

**1. Audit signing key custody.** The agent process holds the Ed25519 session key, so a
fully compromised agent can sign forged entries that verify. The chain is tamper
evident against post hoc modification by anyone else, not against a malicious writer.
Compensating control: every entry carries an akeyless_request_id slot, and a forged
client entry has no matching server side record. Countersigning and external anchoring
are documented future work.

**2. Audit availability is traded for integrity.** If the chain cannot be written, the
agent refuses to execute. This is deliberate: an unaudited privileged action is a worse
outcome than an unavailable agent. Deployments must monitor audit disk usage.

**3. Prompt injection.** Keyward prevents credential exfiltration (the model never sees
a secret) and eliminates standing access (leases die in minutes). It does NOT prevent
an injected agent from misusing capabilities it legitimately holds, such as reading
allowed tables and exfiltrating results through its own output channel. The policy
layer bounds what is reachable; the audit chain records what happened. No stronger
claim is made anywhere in this project.

**Status:** every "Built" row above is backed by an automated test or a live
demonstration recorded in the troubleshooting and verified API docs.
