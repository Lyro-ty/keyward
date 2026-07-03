"""Offline chain verification: recompute hashes, verify signatures, name the first break.

Depends only on the standard library + cryptography so an auditor can run it
without the rest of the stack.
"""

import json
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from cryptography.exceptions import InvalidSignature
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PublicKey

from keyward.audit.chain import GENESIS_SEED, canonical_entry_hash


@dataclass(frozen=True)
class VerificationReport:
    ok: bool
    entries_checked: int
    first_bad_seq: int | None = None
    reason: str | None = None


def _fail(seq: int | None, checked: int, reason: str) -> VerificationReport:
    return VerificationReport(ok=False, entries_checked=checked, first_bad_seq=seq, reason=reason)


def verify_chain_file(path: Path, expected_min_entries: int | None = None) -> VerificationReport:
    lines = [line for line in path.read_text(encoding="utf-8").splitlines() if line.strip()]
    prev_hash = GENESIS_SEED
    public_key: Ed25519PublicKey | None = None

    for index, line in enumerate(lines):
        try:
            entry: dict[str, Any] = json.loads(line)
        except json.JSONDecodeError:
            return _fail(index, index, "entry is not valid JSON")
        if entry.get("seq") != index:
            return _fail(
                index, index, f"sequence break: expected seq {index}, got {entry.get('seq')}"
            )
        if entry.get("prev_hash") != prev_hash:
            return _fail(index, index, "prev_hash does not match previous entry_hash")
        if entry.get("entry_hash") != canonical_entry_hash(entry):
            return _fail(index, index, "entry_hash does not match entry content")
        if entry.get("event") == "chain.genesis":
            try:
                public_key = Ed25519PublicKey.from_public_bytes(
                    bytes.fromhex(str(entry.get("public_key", "")))
                )
            except ValueError:
                return _fail(index, index, "genesis entry has an invalid public key")
        if public_key is None:
            return _fail(index, index, "chain does not begin with a genesis entry")
        try:
            public_key.verify(
                bytes.fromhex(str(entry.get("sig", ""))),
                bytes.fromhex(str(entry["entry_hash"])),
            )
        except (InvalidSignature, ValueError):
            return _fail(index, index, "signature does not verify against the session key")
        prev_hash = str(entry["entry_hash"])

    if expected_min_entries is not None and len(lines) < expected_min_entries:
        return _fail(
            None,
            len(lines),
            f"chain has {len(lines)} entries, expected at least {expected_min_entries} "
            "(possible tail truncation)",
        )
    return VerificationReport(ok=True, entries_checked=len(lines))
