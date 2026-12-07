"""Run one behavioural check against a requirement chosen by date or by export.

A consumer-owned harness, not a general execution adapter (OQ-002 stays open).
It knows one mapping kind, `integer-upper-bound`, declared in the
requirement's `metadata.verification`. The requirement comes from one of:

- a project, read through the scoped SCL read for a realisation, at the
  current time or at a recorded date (`--as-of`, `--timezone`); or
- a validated model export (`--export`), with no project checkout and no Git.

It refuses to run when the context is unresolved or incomplete, and when the
export does not verify. It then runs the independently maintained checker
against the implementation and prints one evidence record: the model
identity (actual cutoff, context or export digest), requirement, acceptance,
mapping, SHA-256 of implementation and checker, the exact invocation, each
input with expected and observed result, and pass or fail. It does not write.

Exit 0 pass, 1 behavioural failure, 3 context unresolved, incomplete or not
verifiable, 4 no checker for the declared mapping.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import subprocess
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
CHECKOUT_TOOLING = HERE.parents[1] / "src" / "tooling"
if (CHECKOUT_TOOLING / "scl").is_dir():
    sys.path.insert(0, str(CHECKOUT_TOOLING))
# Otherwise the installed scl package is used: no checkout is needed.

CHECKERS = {"integer-upper-bound": HERE / "bounds_checker.py"}


def _digest(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def _emit(evidence: dict, code: int) -> int:
    print(json.dumps(evidence, sort_keys=True))
    return code


def _from_project(args, evidence):
    from scl.service import ModelService

    params = {"record_id": args.requirement, "realisation": args.realisation}
    if args.as_of:
        params.update(as_of=args.as_of, timezone=args.timezone)
    read = ModelService(Path(args.root)).execute("get_record", **params)
    if read["status"] != "ok":
        evidence.update(result="unresolved", findings=read["findings"])
        return None
    context = read["data"]["context"]
    evidence["model"] = {"source": "project", "realisation": args.realisation, "requested_as_of": args.as_of,
                         "time": context["time"], "identity": context["identity"],
                         "foundations": context["foundations"], "local_revision": context["local_revision"],
                         "complete": context["complete"], "unavailable": context["unavailable"]}
    if context["status"] != "resolved" or not context["complete"]:
        evidence.update(result="incomplete")
        return None
    return read["data"]["record"]


def _from_export(args, evidence):
    from scl.baseline import ExportedModel

    try:
        model = ExportedModel.load(Path(args.export))
    except (OSError, ValueError, KeyError) as exc:
        evidence.update(result="unverified", findings=[str(exc)])
        return None
    evidence["model"] = {"source": "export", "export": model.identity(), "not_checked": model.report["not_checked"]}
    record = model.get_record(args.requirement)
    if record is None:
        evidence.update(result="unresolved", findings=["The requirement is not in this export."])
    return record


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--root")
    parser.add_argument("--realisation")
    parser.add_argument("--as-of")
    parser.add_argument("--timezone", default="UTC")
    parser.add_argument("--export")
    parser.add_argument("--requirement", required=True)
    parser.add_argument("--implementation", required=True)
    args = parser.parse_args()
    if bool(args.export) == bool(args.root) or (args.root and not args.realisation):
        parser.error("use either --root with --realisation, or --export")
    implementation = Path(args.implementation).resolve()
    evidence: dict = {
        "requirement": args.requirement,
        "implementation": {"path": implementation.name, "sha256": _digest(implementation)},
        "writes": False,
    }
    record = _from_export(args, evidence) if args.export else _from_project(args, evidence)
    if record is None:
        return _emit(evidence, 3)
    metadata = record.get("metadata") if isinstance(record.get("metadata"), dict) else {}
    mapping = metadata.get("verification") if isinstance(metadata.get("verification"), dict) else {}
    evidence["acceptance"] = metadata.get("acceptance")
    evidence["mapping"] = mapping
    checker = CHECKERS.get(mapping.get("check"))
    if checker is None or type(mapping.get("maximum")) is not int:
        evidence["result"] = "no-checker"
        return _emit(evidence, 4)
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
        return _emit(evidence, 3)
    evidence["result"] = "pass" if completed.returncode == 0 else "fail"
    return _emit(evidence, 0 if completed.returncode == 0 else 1)


if __name__ == "__main__":
    raise SystemExit(main())
