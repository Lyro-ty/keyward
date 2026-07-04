# The 3-Minute Demo

**Three beats:** the agent queries without ever seeing a credential, the audit chain
catches a one byte tamper, and break glass kills a live session's access mid run.

## Pre-flight (before recording)

- Stack healthy: `docker compose ps` in `deploy/docker-compose/` shows both
  containers up; `http://localhost:18000/console` loads.
- Repo root `.env` holds the AGENT identity (least privilege, read only role).
- Clean slate: `rm -f demo-chain.jsonl` in the repo root.
- Terminal: comfortable font, `clear`, and use tmux so beat 3 can split panes:
  `tmux new -s demo`, split later with `Ctrl-b %`, switch with `Ctrl-b o`.
- Start capture FIRST: `asciinema rec docs/demo.cast`

## Beat 1: the secretless query (~60s)

```
uv run python examples/reference_agent/agent.py --chain demo-chain.jsonl
```

Point at the output: identity is an access id, the lease is a `tmp_*` user with an
expiry, the answer is rows. No password anywhere on screen. Then prove the user is
real and disposable:

```
docker exec keyward-postgres psql -U postgres -c "select usename from pg_user where usename like 'tmp_%'"
```

**Expected:** one tmp_ user, the same name the agent printed.

## Beat 2: tamper detection (~45s)

```
uv run keyward-verify demo-chain.jsonl
sed -i 's/credential.fetch/credential.fetcH/' demo-chain.jsonl
uv run keyward-verify demo-chain.jsonl; echo "exit=$?"
```

**Expected:** first run prints `OK` with the entry count. After flipping one byte,
`TAMPERING DETECTED at entry seq=2: entry_hash does not match entry content` and
exit code 1. Say out loud: one byte, first broken entry named, offline, no server
involved.

## Beat 3: break glass (~75s)

Split the tmux pane (`Ctrl-b %`). Left pane, start a long running agent:

```
uv run python examples/reference_agent/agent.py --chain demo-chain2.jsonl --loop 10
```

Let it print two successful answers. Right pane, as the operator:

```
akeyless dynamic-secret tmp-creds get --name /keyward/pg-readonly --gateway-url http://localhost:18000
akeyless dynamic-secret tmp-creds delete --name /keyward/pg-readonly \
  --tmp-creds-id '<id from the get>' --gateway-url http://localhost:18000
```

**Expected:** within one loop tick the left pane's next query fails, the agent exits
nonzero. Right pane, land the proof:

```
docker exec keyward-postgres psql -U postgres -c "select usename from pg_user where usename like 'tmp_%'"
```

**Expected:** no rows. The credential is gone from the database itself, killed with
minutes left on its TTL, by an identity the agent does not hold.

Stop the recording (`Ctrl-d`). Play it back once before calling it done:
`asciinema play docs/demo.cast`

**Status:** all three beats were validated live before this script was written; each
"Expected" line is an observed output, not a hope.
