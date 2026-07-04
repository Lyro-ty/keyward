# Keyward Hardening Checklist

**Purpose:** the gap between "the demo works" and "I would run this." Each item says
what to do, why, and how to check it. Items marked DONE were applied during the build;
the rest are the ordered backlog for a production posture.

## Identity and RBAC

- [x] **One identity per workload.** Separate auth methods for operator, gateway, and
  agent. The agent's role can read `/keyward/*` items only.
  Check: `akeyless auth-method list` shows no shared identities. DONE during build
  after starting with a shared key; see troubleshooting.md for what that caused.
- [x] **Gateway allow list is explicit.** Only the operator identity may manage each
  gateway (`ALLOWED_ACCESS_PERMISSIONS` in compose, `allowedAccessPermissions` in
  Helm values). Check: management calls from the agent identity return 401.
- [ ] **Scope the gateway role's target rule.** The build used a `/*` target rule for
  expedience. Narrow it to the specific target paths the gateway brokers.
  Check: `akeyless get-role --name keyward-gateway-role` shows no `/*` target rule.
- [ ] **Rotate any key that ever touched a transcript, ticket, or chat.** Bootstrap
  keys get pasted under deadline pressure; assume exposure and rotate after setup.
  Check: creation dates on access keys postdate the last known exposure.

## Dynamic secret producers

- [ ] **Add VALID UNTIL to creation statements.** Revocation is executed by the
  Gateway; if the Gateway is down at TTL, the temp user survives until it returns.
  Adding `VALID UNTIL` makes Postgres enforce expiry independently (defense in depth):
  `CREATE USER "{{name}}" WITH PASSWORD '{{password}}' VALID UNTIL (now() + interval '10 minutes')`.
  Check: stop the Gateway, wait past TTL, confirm the temp user can no longer log in.
- [x] **Least privilege grants in the producer.** The demo producer grants CONNECT,
  USAGE, SELECT and nothing else. Check: INSERT as a tmp user fails with permission
  denied (validated live).
- [ ] **Tune TTL to task length, not comfort.** 5 minutes suits a query task. Long
  TTLs recreate the standing credential problem one lease at a time.
  Check: `--user-ttl` on every producer has a written justification.
- [ ] **Verify the revoke statement actually runs.** Watch `pg_roles` across a full
  lease lifecycle after any producer change. A typo in the revoke statement fails
  silently at mint time and loudly at cleanup time.

## Break glass

- [x] **Procedure written and rehearsed.** Operator enumerates and kills leases:
  `akeyless dynamic-secret tmp-creds get|delete --name <producer> --gateway-url <gw>`.
  Rehearsed live: lease killed with 4 minutes remaining. Check: run the rehearsal
  quarterly; measure seconds from decision to dead credential.
- [ ] **Alert on break glass use.** Wire the Akeyless Event Center (dynamic-secret
  failure, request-access events) to a channel humans read.

## Audit chain

- [x] **Fail closed on audit write failure.** Enforced in AgentSession, covered by
  tests. Check: `test_audit_failure_blocks_execution_entirely` stays green.
- [ ] **Monitor chain storage.** Fail closed means disk pressure becomes an outage.
  Alert well before the volume fills.
- [ ] **Anchor chain length externally.** The verifier detects edits and reordering;
  silent tail truncation needs an external anchor (`--expect-min` from a separately
  stored counter, or periodic countersigning). Documented limitation, D5.1.

## Platform and supply chain

- [x] **Pinned dependencies with a lock file; gitleaks in CI.** Check: CI is green
  and `uv lock --check` passes.
- [ ] **cosign signed releases and CycloneDX SBOM.** Roadmap for the first tagged
  release.
- [ ] **Pin the Gateway image tag.** The compose file tracks `latest` for the build;
  pin a digest for anything durable. Check: `docker inspect` shows a digest, not a tag.

**Status:** 6 of 14 applied during the build week; the remainder are ordered by risk.
