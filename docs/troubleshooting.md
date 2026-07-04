# Keyward Troubleshooting

**Purpose:** every real error hit while building and operating Keyward, logged as it
happened. Each entry gives the symptom, the diagnosis, the fix, and how to avoid it.
Entries are appended in the order we hit them, newest at the bottom.

## akeyless CLI fails with "cannot execute binary file: Exec format error"

**Symptom:** running any akeyless command fails immediately:

```
$ akeyless configure --access-id 'p-xxxx' --access-key '<redacted>'
-bash: /usr/local/bin/akeyless: cannot execute binary file: Exec format error
```

**Diagnosis:** CPU architecture mismatch. The host is ARM64 but the downloaded binary is
x86-64. Confirm with:

```
$ uname -m
aarch64
$ file /usr/local/bin/akeyless
/usr/local/bin/akeyless: ELF 64-bit LSB executable, x86-64 ...
```

If `uname -m` and the `file` output do not agree, this is your problem.

**Resolution:** download the arm64 build instead:

```
curl -o akeyless https://akeyless-cli.s3.us-east-2.amazonaws.com/cli/latest/production/cli-linux-arm64
chmod +x akeyless && sudo mv akeyless /usr/local/bin/
```

Validation step: `akeyless --version` prints the CLI banner instead of an exec error.

**Prevention:** run `uname -m` before downloading and pick the matching build:

- `x86_64` uses `cli-linux-amd64`
- `aarch64` uses `cli-linux-arm64`

Two follow-up traps we hit on the same host:

- bash caches command locations. After replacing the binary run `hash -r` (or open a
  new terminal) so the shell picks up the new path.
- After any fix, verify with `file $(which akeyless)` and confirm it names your
  architecture, not just that a file exists.

## akeyless update reinstalls the wrong architecture (confirmed bug)

**Symptom:** the CLI works, then breaks again with the same Exec format error right
after running `akeyless update`:

```
$ akeyless update
AKEYLESS CLI was successfully updated to version 1.146.0
$ akeyless --version
-bash: akeyless: cannot execute binary file: Exec format error
```

**Diagnosis:** on an aarch64 host, `akeyless update` downloads the x86-64 build and
overwrites the working arm64 binary. Confirmed by matching the Go BuildID of the
post-update binary to a known amd64 download. This also explains a wrong-arch binary
appearing in a location you already fixed once.

**Resolution:** re-download the arm64 build manually and overwrite the updated binary:

```
curl -o ~/.local/bin/akeyless https://akeyless-cli.s3.us-east-2.amazonaws.com/cli/latest/production/cli-linux-arm64
chmod +x ~/.local/bin/akeyless
```

Validation step: `akeyless --version` prints the version banner and
`file $(which akeyless)` says `ARM aarch64`.

**Prevention:** do not run `akeyless update` on ARM hosts until the updater is
architecture aware. Update by re-downloading the arm64 URL manually. Note the version
banner will keep suggesting `akeyless update`; ignore it on ARM.

*Feedback candidate:* `akeyless update` is not architecture aware. On aarch64 it
replaces a working arm64 CLI with the amd64 build, bricking the install it just
updated. The updater should detect the platform or refuse with a clear message. Also
the `latest` S3 path served 1.140.0 for arm64 while amd64 got 1.146.0, so the update
nag appears on every arm64 invocation.

*Feedback candidate:* the CLI install docs lead with the amd64 URL and do not show an
architecture check first. A one line "run uname -m, then pick your build" note (or a
detect-and-download install script) would prevent this on every ARM host, including
Apple Silicon VMs and Graviton.

## Gateway container fails on ARM with "platform (linux/amd64) does not match"

**Symptom:** `docker compose up` on an aarch64 host warns and the Gateway container
cannot run:

```
! gateway  The requested image's platform (linux/amd64) does not match the detected
host platform (linux/arm64/v8) and no specific platform was requested
```

**Diagnosis:** Akeyless publishes amd64 only images. Confirmed with
`docker manifest inspect akeyless/gateway:latest` (single arch, no arm64 entry; same
for `akeyless/base:latest-akeyless`). Without x86 emulation registered, amd64
containers cannot execute at all. Confirm emulation is missing with:

```
docker run --rm --platform linux/amd64 alpine uname -m
exec /bin/uname: exec format error
```

**Resolution:**

- Register qemu binfmt handlers once per host:
  `docker run --privileged --rm tonistiigi/binfmt --install amd64`
- Validate: `docker run --rm --platform linux/amd64 alpine uname -m` prints `x86_64`.
- Pin the platform in docker-compose.yml under the gateway service:
  `platform: linux/amd64`
- Bring the stack up again. Expect slower Gateway startup under emulation.

**Prevention:** the compose file in this repo now pins `platform: linux/amd64` with a
comment pointing at the binfmt command. Run the binfmt install once on any new ARM
host before `docker compose up`.

*Feedback candidate:* no arm64 Gateway images on Docker Hub. ARM developer machines
(Apple Silicon, Graviton, NVIDIA ARM workstations) must run the Gateway under qemu
emulation, which is undocumented and slow.

## Gateway port bind fails with "address already in use" on 8000

**Symptom:**

```
Error response from daemon: failed to set up container networking: driver failed
programming external connectivity on endpoint keyward-gateway: failed to bind host
port 0.0.0.0:8000/tcp: address already in use
```

**Diagnosis:** another local process already owns port 8000. Find it with:

```
ss -ltnp | grep ':8000'
```

In our case a local developer service was listening on 127.0.0.1:8000.

**Resolution:** remap the Gateway to a free host port instead of killing the other
process. In docker-compose.yml: `"18000:8000"`. The container port stays 8000.

- Gateway console becomes `http://localhost:18000/console`
- Every CLI `--gateway-url` in this project becomes `http://localhost:18000`

Validation step: `docker compose up -d` starts cleanly and the console loads on
port 18000.

**Prevention:** port 8000 is a popular default for local dev servers. This repo's
compose file now uses host port 18000 for the Gateway. If you change it, update every
`--gateway-url` reference in the runbook to match.

## Gateway rejects CLI calls with "AccessId p-xxxx isn't authorized to perform actions on this route"

**Symptom:** the Gateway is healthy, but any client call through it fails:

```
ERROR: Invalid client credentials - AccessId p-xxxx isn't authorized to perform
actions on this route (Gateway: XXXXXXXX)
```

**Diagnosis:** by default a Gateway only accepts requests from the access ID it was
started with (`GATEWAY_ACCESS_ID`). Any other identity, including your own CLI profile
or console login, is denied. Compare the access ID in the error against the one in
your gateway env; if they differ, this is your problem.

**Resolution:** grant the client identity explicit permission via the
`ALLOWED_ACCESS_PERMISSIONS` environment variable on the gateway container:

```
ALLOWED_ACCESS_PERMISSIONS='[{"name": "cli-admin", "access_id": "p-xxxx", "permissions": ["admin"]}]'
```

In this repo, set `CLI_ACCESS_ID` in `deploy/docker-compose/.env` and recreate the
container: `docker compose up -d --force-recreate gateway`.

Validation step: rerun the failing CLI command; the gateway log shows no new
"Invalid client credentials" line.

**Prevention:** decide up front which identities need Gateway access: the gateway's
own ID (automatic) plus each human or service ID that will call it. Add them all to
`ALLOWED_ACCESS_PERMISSIONS` before first start. Scope permissions tighter than
`admin` once things work.

*Feedback candidate:* the deny message names the rejected access ID but not the fix.
A hint like "add this ID to ALLOWED_ACCESS_PERMISSIONS on the Gateway" would turn a
forum search into a config edit.

## Target create fails with 401 "failed to obtain upload secret credentials"

**Symptom:** `akeyless target create db ...` fails even though the CLI authenticates
fine:

```
failed to create target: Desc: failed to obtain upload secret credentials, Error:
Status 401 Unauthorized, Error: UnauthorizedAccess. Message: account id: acc-xxxx,
access id: p-xxxx. unauthorized access for access id p-xxxx.
```

**Diagnosis:** read the access ID in the error carefully. If it is the GATEWAY's
access ID rather than your CLI profile's, the gateway is the one being denied. Target
credentials are uploaded through the Gateway, so the Gateway acts against the SaaS
with its own identity. A newly created auth method has no Access Role, so it is
denied everything by default.

**Resolution:** create an Access Role, grant it item and target permissions, and
associate the gateway's auth method with it:

```
akeyless create-role --name keyward-gateway-role
akeyless set-role-rule --role-name keyward-gateway-role --path "/keyward/*" --capability read --capability create --capability update --capability list
akeyless set-role-rule --role-name keyward-gateway-role --path "/*" --rule-type target-rule --capability read --capability create --capability update --capability list
akeyless assoc-role-am --role-name keyward-gateway-role --am-name <gateway-auth-method-name>
```

Note that `assoc-role-am` takes the auth method NAME, not the p-xxxx access ID.

Validation step: rerun the target create command; it returns without error and the
target appears in `akeyless target list` (or the console Targets page).

**Prevention:** when creating an auth method for a gateway, associate it with an
appropriately scoped Access Role at creation time. Track every identity you create
and what role it holds; unexplained 401s are almost always a role gap on whichever
identity the error names.

*Feedback candidate:* "failed to obtain upload secret credentials" does not say WHICH
identity was denied doing WHAT. Surfacing "the Gateway (p-xxxx) lacks target create
permission" would make this self-service.

## Producer create fails: "pq: password authentication failed for user postgres"

**Symptom:** creating the dynamic secret producer fails while testing the DB
connection through the Gateway:

```
failed to create producer: Failed to create ds producer. Status 400 Bad Request.
Body: failed to initialize postgres DB connection: postgres: could not establish a
connection: pq: password authentication failed for user "postgres"
```

**Diagnosis:** the password stored in the Akeyless target did not match what the
running Postgres actually enforces. Two traps stacked here:

- The official postgres image applies `POSTGRES_PASSWORD` only on FIRST init of the
  data directory. The data directory lives in an anonymous Docker volume that
  survives `docker compose up --force-recreate`. Editing `.env` later changes
  nothing in the live database.
- Do not test the password from inside the container. The image's default pg_hba
  trusts loopback, so `docker exec ... psql -h 127.0.0.1` accepts ANY password.
  Test over the network instead:

```
docker run --rm --network docker-compose_default -e PGPASSWORD=<pwd> \
  postgres:16 psql -h postgres -U postgres -d keyward -c 'select 1'
```

**Resolution:** align `.env` with the password stored in the target, then wipe and
reinitialize the database (it is disposable; seed data reloads from initdb/):

```
docker compose rm -sfv postgres
docker compose up -d
```

The `-v` flag matters: it removes the anonymous data volume. Without it the old
password comes back with the new container.

Validation step: the network psql test above returns rows, and the producer create
command completes without error.

**Prevention:** treat the target password and `POSTGRES_PASSWORD` as one value with
two copies. If they ever drift, either reinitialize the database or update the
target with `akeyless target update db ... --pwd`.

## tmp-creds routes return 401 NotAllowedForThisGateway for the agent identity

**Symptom:** the agent identity can mint credentials, but enumerating or revoking
temp creds fails:

```
Status 401 Unauthorized, Error: NotAllowedForThisGateway. Message: Invalid client
credentials - AccessId p-xxxx isn't authorized to perform actions on this route
```

**Diagnosis:** temp-creds management (`dynamic-secret tmp-creds get|delete`) is a
Gateway management route. It requires the caller to be on the Gateway's
`ALLOWED_ACCESS_PERMISSIONS` list (or be the Gateway's own identity), on top of
having a SaaS role that can read the producer item. A least-privilege agent
identity has neither, by design.

**Resolution:** run break-glass revocation as the operator identity from a second
terminal:

```
akeyless dynamic-secret tmp-creds get --name /keyward/pg-readonly --gateway-url http://localhost:18000
akeyless dynamic-secret tmp-creds delete --name /keyward/pg-readonly --tmp-creds-id <id> --gateway-url http://localhost:18000
```

The operator identity must be in the gateway compose `.env` as `CLI_ACCESS_ID` and
hold an admin (or suitably scoped) SaaS role.

**Prevention:** decide revocation authority up front. Keyward's stance: the agent
never holds gateway-management permissions; break-glass is an operator action.
This is a feature, not a limitation; an injected agent must not be able to manage
the gateway it depends on.

## Pod auth fails: "tokenreviews.authentication.k8s.io is forbidden"

**Symptom:** `akeyless auth --access-type k8s` from a pod fails and the Gateway error
names a ServiceAccount:

```
failed to verify Kubernetes JWT via review API. error: failed to authenticate K8s
cluster with TokenReview, error: tokenreviews.authentication.k8s.io is forbidden:
User "system:serviceaccount:akeyless:default" cannot create resource "tokenreviews"
```

**Diagnosis:** the Gateway validates pod tokens by calling the cluster TokenReview
API as its own ServiceAccount (`--use-gw-service-account`). The Helm chart runs the
gateway as the namespace `default` ServiceAccount, which has no TokenReview
permission out of the box. The error message tells you exactly which ServiceAccount
needs the grant.

**Resolution:** bind the standard delegator ClusterRole to the ServiceAccount named
in the error:

```
kubectl create clusterrolebinding akeyless-gw-tokenreview \
  --clusterrole=system:auth-delegator \
  --serviceaccount=akeyless:default
```

Validation step: rerun the pod auth; it prints `Authentication succeeded.`

**Prevention:** treat the ClusterRoleBinding as part of the gateway install (runbook
chapter 2, step 4). Verify before the first auth attempt:
`kubectl auth can-i create tokenreviews.authentication.k8s.io --as=system:serviceaccount:akeyless:default`

*Feedback candidate:* the Helm chart could ship an optional tokenReviewer RBAC
manifest (or a values flag) for the --use-gw-service-account path; today the k8s-auth
docs show the reviewer objects only for the external-gateway path.
