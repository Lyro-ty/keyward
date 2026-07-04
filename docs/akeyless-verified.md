# Akeyless API shapes — verified against live docs

**Purpose:** working reference for integration code. Every entry below was confirmed
against docs.akeyless.io on 2026-07-02, or observed live against a real Gateway. Where
common assumptions or older references contradict this file, this file wins.

## Corrections to commonly assumed shapes

- **Gateway ports.** Current Gateway serves everything on port **8000**: console at
  `/console`, REST API at `/api/v1` and `/api/v2`. The 8081 REST / 18888 UI layout in
  older references is the legacy `akeyless/base` image. Port 5696 is KMIP only.
  Source: https://docs.akeyless.io/docs/gateway-deploy-standalone-docker.md
- **Producer statement flags.** CLI: `--postgresql-statements` and
  `--postgresql-revoke-statement`. REST/Python SDK use different names:
  `creation_statements` / `revocation_statement` on `DynamicSecretCreatePostgreSql`,
  and the SDK model has no `gateway_url` attribute.
  Sources: https://docs.akeyless.io/docs/create-dynamic-secret-to-sql-db.md,
  https://github.com/akeylesslabs/akeyless-python/blob/master/docs/DynamicSecretCreatePostgreSql.md
- **Database target subcommand.** `akeyless target create db` with `--db-type postgres
  --host --port --user-name --pwd --db-name`. Not `create-db-target`.
  Source: https://docs.akeyless.io/docs/database-targets.md

## Verified command shapes

- **Gateway (standalone Docker):** `akeyless/gateway:latest`, env
  `GATEWAY_ACCESS_ID` / `GATEWAY_ACCESS_KEY` / `GATEWAY_ACCESS_TYPE=access_key`.
- **CLI configure:** `akeyless configure --profile <p> --access-id <id> --access-key <key>`.
- **Create producer:** `akeyless dynamic-secret create postgresql --name <path>
  --target-name <target> --gateway-url <url:8000> --postgresql-statements "..."
  --postgresql-revoke-statement "..." --user-ttl 60m --password-length 16`.
- **Mint credential:** `akeyless dynamic-secret get-value --name <path>`. No
  `--gateway-url` flag; routing uses the producer's stored gateway association.
- **API-key auth method:** `akeyless auth-method create api-key --name <n>` (access key
  shown once). Console path exists for the bootstrap key in a fresh account.
- **Free tier limits:** 5 clients, 5 dynamic secrets, 1 Gateway cluster
  (https://www.akeyless.io/pricing/). Sufficient for this project.

## `dynamic-secret get-value` response — CONFIRMED live (M-1, 2026-07-03)

Observed against a real Gateway (CLI 1.140.0, PostgreSQL producer, 5m TTL):

```json
{
  "id": "tmp_keywardpg-read_p-6zuav45ne6etam_zo2nS",
  "password": "<redacted>",
  "ttl_in_minutes": "5",
  "user": "tmp_keywardpg-read_p-6zuav45ne6etam_zo2nS"
}
```

Differences from what the platform docs led us to expect:

- Field names are `user` and `id`, not `username` / `lease_id`. In this payload `id`
  equals `user`; treat `id` as the lease handle.
- TTL arrives as `ttl_in_minutes`, a STRING ("5"), not `lease_duration` ("768h").
  No `lease_renewable` field observed.
- The temp username prefix is `tmp_` with underscores (also embeds producer path and
  gateway access id), not `tmp.*` with a dot as the docs suggest.
- The broker's `EphemeralCredential` parsing (M1) must map: `user` -> username,
  `password` -> password, `id` -> lease id, `ttl_in_minutes` -> ttl.

## Python SDK — CONFIRMED (akeyless 5.0.28, checked against repo + reference, 2026-07-03)

- Client: `akeyless.Configuration(host=...)` + `V2Api`. The host CAN be a self-hosted
  Gateway; on the new single-port Gateway the REST v2 path is `<gateway>/api/v2`.
  Auth also proxies through the Gateway (it needs outbound 443 to SaaS).
- Auth: `akeyless.Auth(access_id=..., access_key=...)` — access_type default is
  `"access_key"` (NOT "api_key"). UID: `Auth(access_type="universal_identity",
  access_id=..., uid_token=...)`. Response: `res.token`, `res.expiration`.
- Retrieval: `api.dynamic_secret_get_value(akeyless.DynamicSecretGetValue(name=...,
  token=...))` returns a plain dict. Legacy alias `get_dynamic_secret_value` also
  exists; both live, neither deprecated.
- **Break-glass revoke:** `api.dynamic_secret_tmp_creds_delete(
  akeyless.DynamicSecretTmpCredsDelete(name=<producer path>, tmp_creds_id=<id> |
  revoke_all=True, token=...))`. Enumerate live temp creds first with
  `dynamic_secret_tmp_creds_get(name=...)` -> list of TmpUserData(id, ...).
  `gateway_revoke_tmp_users` is deprecated in its favor. **Do NOT use
  `revoke_creds`**: it revokes tokens (not temp users) and the generated SDK method
  sends an empty request body, so it cannot work through the SDK at all.
- Listing: `api.list_items(akeyless.ListItems(path="/keyward",
  type=["dynamic-secret"], token=...))`. Better than `dynamic_secret_list`, which
  takes no path filter.

## Still UNCONFIRMED

- Whether the get-value response shape varies by producer type or CLI/SDK version.
  The shape above is authoritative for PostgreSQL + CLI 1.140.0 only.
- ~~tmp_creds_id mapping~~ **RESOLVED live (2026-07-03):** `TmpUserData.id` from
  tmp-creds-get equals the get-value payload `id` equals the tmp username — our
  `lease_id` is the correct handle for `dynamic-secret-tmp-creds-delete`. Full
  break-glass sequence validated: agent mints, operator enumerates (record carries
  the minting access_id in sub_claims — server-side attribution), operator deletes
  by id, temp user gone from pg_roles within seconds, ~4 minutes before TTL.
  CLI: `akeyless dynamic-secret tmp-creds get|delete --name <path>
  [--tmp-creds-id <id>] --gateway-url <url>`. The invoking identity needs BOTH a
  SaaS admin-tier role AND a gateway allow-list entry — agent identities correctly
  get 401 NotAllowedForThisGateway: break-glass is an operator power, not an
  agent power.
