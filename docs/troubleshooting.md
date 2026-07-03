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

- Re-running the download from shell history fetched the wrong-arch URL a second time.
  After fixing, verify with `file $(which akeyless)` and confirm it says your
  architecture, not just that a file exists.
- bash caches command locations. After replacing the binary run `hash -r` (or open a
  new terminal) so the shell picks up the new path.

*Feedback candidate:* the CLI install docs lead with the amd64 URL and do not show an
architecture check first. A one line "run uname -m, then pick your build" note (or a
detect-and-download install script) would prevent this on every ARM host, including
Apple Silicon VMs and Graviton.
