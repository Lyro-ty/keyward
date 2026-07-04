# Keyward Onboarding Runbook

**Purpose:** stand up the Akeyless platform pieces Keyward depends on, from zero, with a
validation step after every stage. Written from a real deployment; every command here
was run and every error hit along the way is in [troubleshooting.md](troubleshooting.md).

**Chapter 1** covers the docker compose Gateway, the Postgres target, and the dynamic
secret producer. **Chapter 2** covers Kubernetes: Gateway via Helm on a local kind
cluster and pod identity via the Kubernetes auth method.

---

## Chapter 1: Gateway, target, and first dynamic secret (docker compose)

**What you get:** a self hosted Akeyless Gateway and a PostgreSQL target running
locally, a dynamic secret producer that mints short lived read only database users,
and one minted credential used and revoked end to end.

### Prerequisites

- An Akeyless account. The free tier is enough: 1 Gateway cluster, 5 dynamic secrets.
- Docker with compose. On ARM hosts, install qemu handlers once (Akeyless images are
  amd64 only): `docker run --privileged --rm tonistiigi/binfmt --install amd64`
- The akeyless CLI. Run `uname -m` FIRST and download the matching build
  (`cli-linux-amd64` or `cli-linux-arm64`). Do not run `akeyless update` on ARM
  hosts; see troubleshooting.md.
- Outbound 443 to *.akeyless.io.

### Step 1: bootstrap identity and CLI

- In the console (console.akeyless.io), create an API Key auth method for yourself
  as operator. Save the access id and key; the key is shown once.
- Associate it with the built in admin role (Access Roles, Associations).
- Configure the CLI: `akeyless configure --access-id <p-...> --access-key <key>`

**Validation:** `akeyless auth-method list` returns JSON instead of an auth error.

### Step 2: plan identities (three, not one)

Create separate API Key auth methods for the **gateway** and the **agent**. One
identity per workload: audit stays attributable and revocation stays surgical.

- Gateway role: create/read/update/list on `/keyward/*` items plus a target rule
  (scope it; see hardening-checklist.md).
- Agent role: read/list on `/keyward/*` items only.

**Validation:** three auth methods listed, each with exactly one role association.
Expect 401s later if any identity is missing its role; the error names the access id
that lacks permission, and that name is your diagnosis.

### Step 3: bring up the stack

Use `deploy/docker-compose/`. Create `.env` in that directory (never committed):

```
GATEWAY_ACCESS_ID=<gateway p-...>
GATEWAY_ACCESS_KEY=<gateway key>
POSTGRES_PASSWORD=<pick one>
CLI_ACCESS_ID=<operator p-...>
```

`CLI_ACCESS_ID` matters: a Gateway only accepts requests from identities on its
allow list. Then:

```
docker compose up -d
docker compose logs -f gateway
```

The Gateway serves everything on one port, mapped to host 18000 here (8000 is a
popular local port and collisions are common). Startup under ARM emulation takes a
few minutes.

**Validation:** the log prints `finished applying initial configuration`,
`http://localhost:18000/console` loads, and
`docker exec keyward-postgres psql -U postgres -d keyward -c "select count(*) from signups"`
returns 5.

### Step 4: create the database target

```
akeyless target create db --name keyward-postgres --db-type postgres \
  --host postgres --port 5432 --user-name postgres \
  --pwd '<POSTGRES_PASSWORD>' --db-name keyward
```

Two traps, both hit during the original build:

- `--host` is `postgres`, the compose service name. The GATEWAY makes this
  connection from inside the compose network; `localhost` fails.
- The password here and `POSTGRES_PASSWORD` in `.env` are one value with two copies.
  If they drift, producer creation fails with `password authentication failed`.
  Postgres only applies `POSTGRES_PASSWORD` on first init of its data volume; see
  troubleshooting.md before you edit `.env` and expect anything to change.

**Validation:** `akeyless target get --name keyward-postgres` shows the target.

### Step 5: create the dynamic secret producer

```
akeyless dynamic-secret create postgresql \
  --name /keyward/pg-readonly \
  --target-name keyward-postgres \
  --gateway-url 'http://localhost:18000' \
  --postgresql-statements "CREATE USER \"{{name}}\" WITH PASSWORD '{{password}}'; GRANT CONNECT ON DATABASE keyward TO \"{{name}}\"; GRANT USAGE ON SCHEMA public TO \"{{name}}\"; GRANT SELECT ON ALL TABLES IN SCHEMA public TO \"{{name}}\";" \
  --postgresql-revoke-statement "REASSIGN OWNED BY \"{{name}}\" TO {{userHost}}; DROP OWNED BY \"{{name}}\"; SELECT pg_terminate_backend(pid) FROM pg_stat_activity WHERE usename = '{{name}}'; DROP USER \"{{name}}\";" \
  --user-ttl 5m --password-length 16
```

The grants are the least privilege contract: CONNECT, USAGE, SELECT, nothing else.
Producer creation tests the database connection through the Gateway, so a failure
here is a target or network problem, not a producer problem.

**Validation:** `Dynamic secret /keyward/pg-readonly successfully created`.

### Step 6: mint, use, watch it die

```
akeyless dynamic-secret get-value --name /keyward/pg-readonly
```

Returns `user`, `password`, `id`, `ttl_in_minutes` (the exact shape is documented in
akeyless-verified.md; it differs from what you might expect from the docs). Then:

```
psql "host=localhost port=5432 dbname=keyward user=<tmp user> password=<pw>" \
  -c "select count(*) from signups" \
  -c "insert into signups (email) values ('x@x.com')"
```

**Expected result:** the SELECT returns 5, the INSERT fails with permission denied.
After the 5 minute TTL, confirm cleanup:

```
docker exec keyward-postgres psql -U postgres -c "\du"
```

**Expected result:** the tmp_ user is gone. No cleanup code ran anywhere; the
Gateway executed the revoke statement at expiry.

**Status:** Gateway healthy, target connected, producer minting, least privilege
proven in both directions, expiry and revocation observed.

---

## Chapter 2: Kubernetes identity, zero stored secrets

**What you get:** a pod that authenticates to Akeyless using only its projected
ServiceAccount token. No API key in the pod, no secret in the image, no env var to
leak. The Gateway validates the token against the cluster's TokenReview API.

### Prerequisites

- A working Akeyless account with a gateway identity (API key auth method) and an
  operator identity with an admin role.
- Docker running. On ARM hosts: qemu binfmt handlers installed once via
  `docker run --privileged --rm tonistiigi/binfmt --install amd64` (Akeyless images
  are amd64 only).
- `kind`, `helm`, and `kubectl` installed. Match your CPU architecture: run `uname -m`
  first, download the matching build.
- Network: the cluster needs outbound 443 to *.akeyless.io.

### Step 1: create the cluster

```
kind create cluster --name keyward
kubectl wait --for=condition=Ready node/keyward-control-plane --timeout=120s
```

**Validation:** `kubectl get nodes` shows one node, STATUS `Ready`.

### Step 2: gateway credentials as a Kubernetes Secret

The Helm chart reads the gateway access key from a Secret you create up front. The key
never lives in values.yaml or the chart release.

```
kubectl create namespace akeyless
kubectl create secret generic access-key -n akeyless \
  --from-literal=gateway-access-key='<GATEWAY_ACCESS_KEY>'
```

**Validation:** `kubectl get secret access-key -n akeyless` returns the secret.

### Step 3: install the Gateway with Helm

Use `deploy/k8s/values.yaml` from this repo. It sets three things that matter:

- `gatewayAuth`: the gateway's access ID plus the Secret from step 2.
- `allowedAccessPermissions`: the operator identity that may manage this gateway.
  A gateway trusts only its own identity unless you list others here. If you skip
  this, every management call later returns `NotAllowedForThisGateway`.

```
helm repo add akeyless https://akeylesslabs.github.io/helm-charts
helm repo update
helm install gw akeyless/akeyless-gateway -n akeyless -f deploy/k8s/values.yaml
kubectl get pods -n akeyless -w
```

On ARM hosts the gateway runs under qemu emulation. Expect a few minutes, not seconds.
Slow is not broken.

**Validation:** both pods reach `READY 1/1` (`unified-gw-akeyless-gateway-*` and the
cache), and the new gateway cluster appears in the Akeyless console.

### Step 4: let the gateway call TokenReview

The gateway validates pod tokens by calling the cluster's TokenReview API. The chart
runs the gateway as the `default` ServiceAccount in its namespace, which cannot do
that out of the box. Grant it the standard delegator role:

```
kubectl create clusterrolebinding akeyless-gw-tokenreview \
  --clusterrole=system:auth-delegator \
  --serviceaccount=akeyless:default
```

Skip this and pod authentication fails with
`tokenreviews.authentication.k8s.io is forbidden`. The error names the exact
ServiceAccount to bind; see troubleshooting.md.

**Validation:** `kubectl auth can-i create tokenreviews.authentication.k8s.io --as=system:serviceaccount:akeyless:default` prints `yes`.

### Step 5: create the Kubernetes auth method

Bind it to a specific ServiceAccount and namespace. The binding is the least privilege
control: any pod outside it is refused, even with a valid cluster token.

```
akeyless auth-method create k8s --name /keyward/k8s-agents \
  --bound-sa-names keyward-agent-sa --bound-namespaces default --json
```

Save the JSON output somewhere private. It contains the `access_id` and the `prv_key`
(an RSA signing key, shown once). Do not commit it, do not paste it into chat tools.

**Validation:** the auth method appears in the console under Users and Auth Methods.

### Step 6: configure K8s auth on the gateway

The config lives on the gateway, so the command targets the gateway's API. From
outside the cluster, port-forward first:

```
kubectl port-forward -n akeyless svc/gw-akeyless-gateway 18001:8000 &

akeyless gateway-create-k8s-auth-config --name keyward-k8s-conf \
  --gateway-url http://localhost:18001 \
  --access-id '<access_id from step 5>' \
  --signing-key '<prv_key from step 5>' \
  --use-gw-service-account
```

`--use-gw-service-account` tells the gateway to do TokenReview as its own
ServiceAccount (the one you empowered in step 4). That is why no API server address,
reviewer JWT, or CA cert is needed here. Those flags exist for gateways running
outside the cluster.

**Validation:** the command prints `K8S Auth config keyward-k8s-conf successfully
created`.

### Step 7: authenticate from a pod (the whole point)

```
kubectl create serviceaccount keyward-agent-sa
kubectl run keyward-test --image=ubuntu:24.04 \
  --overrides='{"spec":{"serviceAccountName":"keyward-agent-sa"}}' -- sleep infinity
kubectl exec -it keyward-test -- bash
```

Inside the pod:

```
apt-get update -qq && apt-get install -y -qq curl
curl -fso /usr/local/bin/akeyless \
  https://akeyless-cli.s3.us-east-2.amazonaws.com/cli/latest/production/cli-linux-arm64
chmod +x /usr/local/bin/akeyless

akeyless auth --access-type k8s \
  --access-id '<access_id from step 5>' \
  --gateway-url http://gw-akeyless-gateway.akeyless.svc.cluster.local:8000 \
  --k8s-auth-config-name keyward-k8s-conf
```

**Expected result:** `Authentication succeeded.` followed by a temporary token. The
pod presented nothing except the ServiceAccount token Kubernetes projected into it.

### Step 8: prove the binding (negative test)

Run the same auth from a pod on the `default` ServiceAccount:

```
kubectl run keyward-impostor --image=ubuntu:24.04 -- sleep infinity
```

Repeat the step 7 commands inside it.

**Expected result:** `Status 401 Unauthorized, Error: AuthenticationFailed`. A valid
cluster token from the wrong ServiceAccount is refused. That is the binding doing its
job.

### Cleanup

```
kubectl delete pod keyward-test keyward-impostor
kind delete cluster --name keyward   # when done with the chapter entirely
```

**Status:** cluster running, Gateway healthy under Helm, pod identity working with
zero stored secrets, binding enforced in both directions.
