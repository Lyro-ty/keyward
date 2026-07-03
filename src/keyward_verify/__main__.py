"""CLI: `keyward-verify <chain.jsonl>` — exit 0 clean, 1 tampered, 2 usage error."""

import argparse
import sys
from pathlib import Path

from keyward.audit import verify_chain_file


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        prog="keyward-verify",
        description="Verify a Keyward audit chain offline: hashes, signatures, ordering.",
    )
    parser.add_argument("chain", type=Path, help="path to the chain .jsonl file")
    parser.add_argument(
        "--expect-min",
        type=int,
        default=None,
        metavar="N",
        help="fail if the chain has fewer than N entries (tail-truncation check)",
    )
    args = parser.parse_args(argv)

    if not args.chain.is_file():
        print(f"keyward-verify: no such file: {args.chain}", file=sys.stderr)
        return 2

    report = verify_chain_file(args.chain, expected_min_entries=args.expect_min)
    if report.ok:
        print(f"OK: {report.entries_checked} entries verified (hashes, signatures, ordering)")
        return 0
    location = f"entry seq={report.first_bad_seq}" if report.first_bad_seq is not None else "chain"
    print(f"TAMPERING DETECTED at {location}: {report.reason}", file=sys.stderr)
    print(f"({report.entries_checked} entries verified before the break)", file=sys.stderr)
    return 1


if __name__ == "__main__":
    sys.exit(main())
