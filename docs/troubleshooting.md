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
