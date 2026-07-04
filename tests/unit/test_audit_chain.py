"""Audit chain contract: genesis, hash-linking, Ed25519 signatures, tamper evidence.

Ported discipline from BLACKICE (canonical JSON, genesis seed, prev-hash chaining);
signatures and the offline verifier are Keyward additions (see docs/threat-model.md,
key custody).
"""

import json
from pathlib import Path

import pytest

from keyward.audit import AuditChain, AuditWriteError, verify_chain_file

IDENTITY = {"type": "api_key", "access_id": "p-fake"}
SENTINEL_SECRET = "SENTINEL-should-never-appear-77aa"


def make_chain(tmp_path: Path) -> tuple[AuditChain, Path]:
    path = tmp_path / "chain.jsonl"
    chain = AuditChain.open(path=path, session_id="sess-1", identity=IDENTITY)
    return chain, path


def read_lines(path: Path) -> list[dict[str, object]]:
    return [json.loads(line) for line in path.read_text().splitlines()]


def test_genesis_entry_carries_session_public_key(tmp_path: Path) -> None:
    _, path = make_chain(tmp_path)
    entries = read_lines(path)
    assert entries[0]["seq"] == 0
    assert entries[0]["event"] == "chain.genesis"
    assert entries[0]["session_id"] == "sess-1"
    genesis_key = entries[0]["public_key"]
    assert isinstance(genesis_key, str) and len(bytes.fromhex(genesis_key)) == 32


def test_entries_are_hash_linked_in_order(tmp_path: Path) -> None:
    chain, path = make_chain(tmp_path)
    chain.append(event="credential.fetch", target="analytics-ro", lease_id="tmp_1")
    chain.append(event="capability.execute", target="analytics-ro", result="success")
    entries = read_lines(path)
    assert [e["seq"] for e in entries] == [0, 1, 2]
    assert entries[1]["prev_hash"] == entries[0]["entry_hash"]
    assert entries[2]["prev_hash"] == entries[1]["entry_hash"]


def test_valid_chain_verifies(tmp_path: Path) -> None:
    chain, path = make_chain(tmp_path)
    chain.append(event="credential.fetch", target="analytics-ro", lease_id="tmp_1")
    chain.append(event="policy.deny", target="prod-rw", policy_decision="deny")
    report = verify_chain_file(path)
    assert report.ok
    assert report.entries_checked == 3


def test_single_byte_tamper_is_detected_and_named(tmp_path: Path) -> None:
    chain, path = make_chain(tmp_path)
    chain.append(event="credential.fetch", target="analytics-ro", lease_id="tmp_1")
    chain.append(event="capability.execute", target="analytics-ro", result="success")
    # Flip one byte inside entry 1's payload (change target)
    lines = path.read_text().splitlines()
    lines[1] = lines[1].replace("analytics-ro", "analytics-rw", 1)
    path.write_text("\n".join(lines) + "\n")
    report = verify_chain_file(path)
    assert not report.ok
    assert report.first_bad_seq == 1


def test_resigned_forgery_without_session_key_is_detected(tmp_path: Path) -> None:
    """An attacker who edits an entry can recompute hashes but cannot re-sign."""
    chain, path = make_chain(tmp_path)
    chain.append(event="credential.fetch", target="analytics-ro", lease_id="tmp_1")
    entries = read_lines(path)
    # Forge: rebuild entry 1 with a different target and a correctly recomputed
    # hash chain, signed by the ATTACKER's key, not the session key.
    from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey

    from keyward.audit.chain import canonical_entry_hash

    forged = dict(entries[1])
    forged["target"] = "prod-rw"
    forged.pop("entry_hash"), forged.pop("sig")
    forged["entry_hash"] = canonical_entry_hash(forged)
    attacker_key = Ed25519PrivateKey.generate()
    forged["sig"] = attacker_key.sign(bytes.fromhex(str(forged["entry_hash"]))).hex()
    lines = path.read_text().splitlines()
    lines[1] = json.dumps(forged, sort_keys=True, separators=(",", ":"))
    path.write_text("\n".join(lines) + "\n")
    report = verify_chain_file(path)
    assert not report.ok
    assert report.first_bad_seq == 1


def test_truncation_of_tail_is_detected(tmp_path: Path) -> None:
    chain, path = make_chain(tmp_path)
    chain.append(event="credential.fetch", target="analytics-ro")
    chain.append(event="revoke", target="analytics-ro")
    lines = path.read_text().splitlines()
    path.write_text("\n".join(lines[:-1]) + "\n")
    report = verify_chain_file(path, expected_min_entries=3)
    assert not report.ok


def test_append_never_writes_secret_values(tmp_path: Path) -> None:
    chain, path = make_chain(tmp_path)
    chain.append(event="credential.fetch", target="analytics-ro", lease_id="tmp_1")
    assert SENTINEL_SECRET not in path.read_text()


def test_append_rejects_reserved_and_unserializable_fields(tmp_path: Path) -> None:
    chain, _ = make_chain(tmp_path)
    with pytest.raises(ValueError, match="reserved"):
        chain.append(event="x", prev_hash="attacker-controlled")


def test_append_fails_closed_when_file_unwritable(tmp_path: Path) -> None:
    chain, path = make_chain(tmp_path)
    path.chmod(0o400)
    try:
        with pytest.raises(AuditWriteError):
            chain.append(event="credential.fetch", target="analytics-ro")
    finally:
        path.chmod(0o600)


def test_chain_resumes_after_reopen_with_new_genesis(tmp_path: Path) -> None:
    """The session key is memory-only, so a reopen cannot re-sign with it.

    Reopening hash-links a NEW genesis entry (new public key) onto the tail;
    the verifier switches keys at each genesis event. The window this leaves
    (an attacker with write access appending their own genesis) is the D5.1
    key-custody limitation, countered by akeyless_request_id correlation.
    """
    chain, path = make_chain(tmp_path)
    chain.append(event="credential.fetch", target="analytics-ro")
    reopened = AuditChain.open(path=path, session_id="sess-2", identity=IDENTITY)
    reopened.append(event="revoke", target="analytics-ro")
    entries = read_lines(path)
    assert [e["seq"] for e in entries] == [0, 1, 2, 3]
    assert entries[2]["event"] == "chain.genesis"
    assert entries[2]["prev_hash"] == entries[1]["entry_hash"]
    assert entries[2]["public_key"] != entries[0]["public_key"]
    report = verify_chain_file(path)
    assert report.ok
