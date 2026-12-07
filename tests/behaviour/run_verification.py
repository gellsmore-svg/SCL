"""Run one behavioural check against the requirement a realisation has pinned.

Not a general execution adapter (OQ-002 stays open). It knows one mapping kind,
`integer-upper-bound`, declared in the pinned requirement's
`metadata.verification`. It reads that requirement through the scoped,
verified SCL read (`get_record` with `realisation`), so the bound comes from
the pinned historical contract, never from the live record. It then runs the
independent checker against the implementation and prints one evidence record:
context identity and pins, requirement and revision, mapping, the SHA-256 of
the implementation and the checker, the exact invocation, each input with the
expected and observed result, and pass or fail. It does not write.

Exit 0 pass, 1 behavioural failure, 3 the pinned context did not resolve,
4 no checker for the declared mapping.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "src" / "tooling"))

from scl.service import ModelService  # noqa: E402

CHECKERS = {"integer-upper-bound": Path(__file__).resolve().parent / "bounds_checker.py"}


def _digest(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--root", required=True)
    parser.add_argument("--realisation", required=True)
    parser.add_argument("--requirement", required=True)
    parser.add_argument("--implementation", required=True)
    args = parser.parse_args()
    implementation = Path(args.implementation).resolve()
    evidence: dict = {
        "realisation": args.realisation,
        "requirement": args.requirement,
        "implementation": {"path": implementation.name, "sha256": _digest(implementation)},
        "writes": False,
    }
    read = ModelService(Path(args.root)).execute("get_record", record_id=args.requirement, realisation=args.realisation)
    if read["status"] != "ok":
        evidence.update(result="unresolved", findings=read["findings"])
        print(json.dumps(evidence, sort_keys=True))
        return 3
    record, context = read["data"]["record"], read["data"]["context"]
    evidence["revision"] = read["data"].get("revision")
    evidence["context"] = {key: context[key] for key in ("identity", "pins", "local_revision", "complete")}
    metadata = record.get("metadata") if isinstance(record.get("metadata"), dict) else {}
    mapping = metadata.get("verification") if isinstance(metadata.get("verification"), dict) else {}
    evidence["acceptance"] = metadata.get("acceptance")
    evidence["mapping"] = mapping
    checker = CHECKERS.get(mapping.get("check"))
    if checker is None or type(mapping.get("maximum")) is not int:
        evidence["result"] = "no-checker"
        print(json.dumps(evidence, sort_keys=True))
        return 4
    invocation = [sys.executable, "-I", str(checker), "--maximum", str(mapping["maximum"]), "--implementation", str(implementation)]
    evidence["checker"] = {"path": checker.name, "sha256": _digest(checker)}
    evidence["invocation"] = [Path(invocation[0]).name, "-I", checker.name, "--maximum", str(mapping["maximum"]),
                              "--implementation", implementation.name]
    completed = subprocess.run(invocation, capture_output=True, text=True, check=False, timeout=120)
    evidence["checker_exit"] = completed.returncode
    try:
        evidence["cases"] = json.loads(completed.stdout)["cases"]
    except (json.JSONDecodeError, KeyError):
        evidence.update(result="error", stderr=completed.stderr[-500:])
        print(json.dumps(evidence, sort_keys=True))
        return 3
    evidence["result"] = "pass" if completed.returncode == 0 else "fail"
    print(json.dumps(evidence, sort_keys=True))
    return 0 if completed.returncode == 0 else 1


if __name__ == "__main__":
    raise SystemExit(main())
