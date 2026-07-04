"""Hash-linked, Ed25519-signed audit chain (JSON Lines).

Hash-chain discipline ported from BLACKICE's AuditLogger (genesis seed,
canonical JSON, prev-hash linking, resume-from-tail). Keyward additions:
per-session Ed25519 signatures with the public key recorded in a genesis
entry, JSONL for offline verification, and fail-closed append.

Key custody (see docs/threat-model.md): the signing key lives in process memory,
so a fully compromised writer can sign forged entries. The chain is
tamper-evident against post-hoc modification by third parties, NOT against
a malicious writer; `akeyless_request_id` correlation covers that gap.
"""

import hashlib
import json
import os
from collections.abc import Callable
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey

from keyward.errors import AuditWriteError

GENESIS_SEED = hashlib.sha256(b"KEYWARD_GENESIS").hexdigest()

# Fields the chain itself owns; callers may not supply them.
RESERVED_FIELDS = frozenset(
    {"seq", "ts", "session_id", "identity", "event", "prev_hash", "entry_hash", "sig", "public_key"}
)


def _canonical(obj: dict[str, Any]) -> str:
    return json.dumps(obj, sort_keys=True, separators=(",", ":"))


def canonical_entry_hash(entry: dict[str, Any]) -> str:
    """SHA-256 over the canonicalized entry, excluding entry_hash and sig.

    prev_hash IS included, which is what links each entry to the whole
    history before it.
    """
    body = {k: v for k, v in entry.items() if k not in ("entry_hash", "sig")}
    return hashlib.sha256(_canonical(body).encode()).hexdigest()


def _utcnow() -> datetime:
    return datetime.now(UTC)


class AuditChain:
    """Append-only signed chain bound to one session.

    Use `AuditChain.open(...)`; the constructor is internal.
    """

    def __init__(
        self,
        path: Path,
        session_id: str,
        identity: dict[str, str],
        signer: Ed25519PrivateKey,
        seq: int,
        prev_hash: str,
        now: Callable[[], datetime],
    ) -> None:
        self._path = path
        self._session_id = session_id
        self._identity = dict(identity)
        self._signer = signer
        self._seq = seq
        self._prev_hash = prev_hash
        self._now = now

    @classmethod
    def open(
        cls,
        path: Path,
        session_id: str,
        identity: dict[str, str],
        now: Callable[[], datetime] = _utcnow,
    ) -> "AuditChain":
        """Open (or continue) a chain file and write this session's genesis entry.

        The session key is memory-only, so continuing an existing file always
        starts a new key segment: a fresh genesis entry hash-linked to the tail.
        """
        seq, prev_hash = 0, GENESIS_SEED
        if path.exists() and path.stat().st_size > 0:
            last_line = path.read_text().splitlines()[-1]
            tail = json.loads(last_line)
            seq = int(tail["seq"]) + 1
            prev_hash = str(tail["entry_hash"])
        signer = Ed25519PrivateKey.generate()
        chain = cls(
            path=path,
            session_id=session_id,
            identity=identity,
            signer=signer,
            seq=seq,
            prev_hash=prev_hash,
            now=now,
        )
        public_key = signer.public_key().public_bytes_raw().hex()
        chain._append_raw("chain.genesis", {"public_key": public_key})
        return chain

    def append(self, event: str, **fields: Any) -> dict[str, Any]:
        """Append a signed entry. Raises AuditWriteError if it cannot be persisted.

        Never pass secret material; fields land verbatim in the chain file.
        """
        clashes = RESERVED_FIELDS.intersection(fields)
        if clashes:
            raise ValueError(f"reserved audit fields may not be supplied: {sorted(clashes)}")
        clean = {k: v for k, v in fields.items() if v is not None}
        return self._append_raw(event, clean)

    def _append_raw(self, event: str, fields: dict[str, Any]) -> dict[str, Any]:
        entry: dict[str, Any] = {
            "seq": self._seq,
            "ts": self._now().isoformat(),
            "session_id": self._session_id,
            "identity": self._identity,
            "event": event,
            **fields,
            "prev_hash": self._prev_hash,
        }
        entry["entry_hash"] = canonical_entry_hash(entry)
        entry["sig"] = self._signer.sign(bytes.fromhex(entry["entry_hash"])).hex()
        line = _canonical(entry)
        try:
            with self._path.open("a", encoding="utf-8") as handle:
                handle.write(line + "\n")
                handle.flush()
                os.fsync(handle.fileno())
        except OSError as exc:
            raise AuditWriteError(f"cannot append audit entry to {self._path}: {exc}") from exc
        self._seq += 1
        self._prev_hash = entry["entry_hash"]
        return entry
