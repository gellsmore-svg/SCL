"""Run one acceptance check against a resolved historical contract.

This harness is not a general execution adapter. It verifies the SHA-256 of one
revision file, reads that snapshot, and runs an independent checker over the
pinned acceptance text. It does not read the live record, and it does not write.
A product suite that SCL cannot express remains OQ-002.
"""

from __future__ import annotations

import argparse
import json
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src" / "tooling"))

from scl.foundations import resolve_revision  # noqa: E402


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--root", required=True)
    parser.add_argument("--record", required=True)
    parser.add_argument("--revision", required=True)
    parser.add_argument("--checker", required=True)
    parser.add_argument("--marker", required=True)
    args = parser.parse_args()
    root = Path(args.root)
    document, rule, message = resolve_revision(root, args.revision)
    report = {
        "record": args.record,
        "revision": args.revision,
        "marker": args.marker,
        "checker": args.checker,
        "rule": rule,
        "writes": False,
    }
    if rule or document is None:
        report["status"] = "unresolved"
        report["message"] = message or "Pinned revision is not available."
        print(json.dumps(report))
        return 4 if rule is None else 3
    records = document.get("records") if isinstance(document.get("records"), dict) else {}
    stored = records.get(args.record)
    if not isinstance(stored, dict):
        report["status"] = "missing-record"
        report["message"] = "The pinned snapshot has no such record."
        print(json.dumps(report))
        return 4
    # A per-foundation revision keeps the live record shape (semantic metadata
    # under "metadata"); an earlier global or legacy snapshot stored it flat.
    meaning = stored.get("metadata") if isinstance(stored.get("metadata"), dict) else stored
    acceptance = meaning.get("acceptance") if isinstance(meaning.get("acceptance"), str) else ""
    report["actual"] = acceptance
    checker = subprocess.run(
        [sys.executable, args.checker, args.marker],
        input=acceptance,
        text=True,
        capture_output=True,
    )
    report["checker_exit"] = checker.returncode
    report["status"] = "pass" if checker.returncode == 0 else "fail"
    print(json.dumps(report))
    if checker.returncode in {0, 1}:
        return checker.returncode
    return 3


if __name__ == "__main__":
    raise SystemExit(main())
