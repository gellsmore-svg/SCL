"""End-to-end large proposal measurement through the real ModelService.

Not a unit test. Run from the repository root:

    python tests/large_proposal_benchmark.py 225 1000 5000 10000
    python tests/large_proposal_benchmark.py --profile 5000

Each size runs in a fresh subprocess for a clean peak-memory reading, on a
disposable scratch model (the ``seed`` fixture used by the service tests).
Phases: propose_change, validate_proposal, update_proposal (full
replacement), preview_change, approve_change, commit_change, then a fresh
ModelService reload with validate_model. Failure controls: stale expected
revision, one invalid operation in a full batch, and an injected disk
failure part-way through the commit transaction. The approval uses the
scratch identity ``scratch-benchmark`` on a temporary model only; it is not
a human review of any real model.

Prints one JSON object per size.
"""

from __future__ import annotations

import cProfile
import json
import pstats
import resource
import subprocess
import sys
import tempfile
import time
from pathlib import Path
from unittest.mock import patch

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
sys.path.insert(0, str(HERE))
sys.path.insert(0, str(ROOT / "src" / "tooling"))

REVIEWER = "scratch-benchmark"


def changes_for(count: int, prefix: str = "large") -> list[dict]:
    """``count`` coherent operations: requirement records and their specifies links."""
    # One or two questions always keep the question register present (and the
    # total exact); the rest are requirement records with their links.
    pairs = (count - 1) // 2
    questions = count - 2 * pairs
    changes = []
    for index in range(pairs):
        record_id = f"requirement-{prefix}-{index:05d}"
        changes.append(
            {
                "op": "add_record",
                "record": {
                    "id": record_id,
                    "type": "Requirement",
                    "name": f"Large batch rule {prefix} {index}",
                    "description": f"The system shall preserve submitted reason number {index} exactly.",
                    "status": "proposed",
                    "metadata": {
                        "basis": "inferred",
                        "inference": "Synthetic benchmark requirement; no product meaning.",
                        "acceptance": f"Given reason {index}, when stored, then the exact reason can be read.",
                    },
                },
            }
        )
        changes.append(
            {
                "op": "add_relationship",
                "relationship": {
                    "type": "specifies",
                    "from": record_id,
                    "to": "model-a",
                    "rationale": "Synthetic benchmark link to the fixture model.",
                    "id": f"{record_id}-specifies-model-a",
                },
            }
        )
    for number in range(questions):
        changes.append(
            {
                "op": "add_question",
                "question": {
                    "ID": f"OQ-{900 + 10 * len(prefix) + number:03d}",
                    "Question": "Does a synthetic benchmark question need an answer?",
                    "Context": "Synthetic benchmark padding.",
                    "Raised by": "benchmark",
                    "Date raised": "2026-12-09",
                    "Status": "open",
                    "Risk Level": "Low",
                    "Owner": "benchmark",
                    "Blocks": "None",
                    "Resolution": "unresolved",
                    "Evidence": "none",
                },
            }
        )
    return changes


def _peak_mib() -> float:
    return resource.getrusage(resource.RUSAGE_SELF).ru_maxrss / 1024


def run(count: int, profile: bool = False) -> dict:
    from test_service import seed

    from scl.service import ModelService

    result = {"operations": count, "phases_ms": {}, "controls": {}}
    with tempfile.TemporaryDirectory() as tmp:
        root = seed(Path(tmp) / "project")
        service = ModelService(root)
        revision = service.execute("get_model_revision")["model_revision"]
        changes = changes_for(count)
        result["request_bytes"] = len(json.dumps({"changes": changes}).encode())

        def timed(name, operation, **params):
            began = time.perf_counter()
            response = service.execute(operation, **params)
            result["phases_ms"][name] = round((time.perf_counter() - began) * 1000, 1)
            assert response["status"] == "ok", (name, response.get("findings"))
            return response["data"]

        profiler = cProfile.Profile() if profile else None
        if profiler:
            profiler.enable()
        proposal = timed("propose_change", "propose_change", title=f"Large benchmark {count}", changes=changes, expected_revision=revision)
        assert proposal["validation_status"] == "valid", proposal["validation_findings"][:3]
        pid = proposal["proposal_id"]
        timed("validate_proposal", "validate_proposal", proposal_id=pid)
        updated = timed(
            "update_proposal",
            "update_proposal",
            proposal_id=pid,
            changes=changes,
            expected_revision=revision,
            expected_proposal_revision=proposal["proposal_revision"],
        )
        timed("preview_change", "preview_change", proposal_id=pid, reviewer=REVIEWER, limit=5)
        timed("approve_change", "approve_change", proposal_id=pid, identity=REVIEWER, expected_revision=revision)
        committed = timed("commit_change", "commit_change", proposal_id=pid, expected_revision=revision)
        if profiler:
            profiler.disable()
        began = time.perf_counter()
        reloaded = ModelService(root)
        validation = reloaded.execute("validate_model")
        result["phases_ms"]["reload_validate_model"] = round((time.perf_counter() - began) * 1000, 1)
        assert validation["status"] == "ok" and not validation["findings"], validation["findings"][:3]
        new_revision = reloaded.execute("get_model_revision")["model_revision"]
        result["committed_revision"] = committed.get("committed_revision")
        result["proposal_revision"] = updated["proposal_revision"]
        result["model_bytes"] = sum(p.stat().st_size for p in (root / "knowledge").rglob("*.json"))
        result["peak_rss_mib_after_cycle"] = round(_peak_mib(), 1)

        # Control: stale expected revision is refused.
        stale = reloaded.execute("propose_change", title="Stale control", changes=changes_for(2, "stale"), expected_revision=revision)
        result["controls"]["stale_revision"] = [f["rule"] for f in stale.get("findings", [])][:1] or stale["status"]

        # Control: one invalid operation in a full batch rejects the whole request.
        bad = changes_for(count, "bad")
        bad[len(bad) // 2] = {"op": "bypass_review"}
        rejected = reloaded.execute("propose_change", title="Invalid control", changes=bad, expected_revision=new_revision)
        result["controls"]["invalid_operation"] = [f["rule"] for f in rejected.get("findings", [])][:1] or rejected["status"]

        # Control: injected disk failure part-way through a large commit leaves canonical bytes unchanged.
        second = reloaded.execute("propose_change", title="Rollback control", changes=changes_for(count, "rollback"), expected_revision=new_revision)
        assert second["status"] == "ok" and second["data"]["validation_status"] == "valid", second.get("findings")
        spid = second["data"]["proposal_id"]
        reloaded.execute("approve_change", proposal_id=spid, identity=REVIEWER, expected_revision=new_revision)
        storage = reloaded.storage
        before = storage.snapshot()
        original = storage._replace
        calls = {"n": 0}

        def fail_part_way(name, data):
            calls["n"] += 1
            if calls["n"] == 4:
                raise OSError("injected disk failure")
            original(name, data)

        with patch.object(storage, "_replace", side_effect=fail_part_way):
            failed = reloaded.execute("commit_change", proposal_id=spid, expected_revision=new_revision)
        result["controls"]["rollback"] = {
            "status": failed["status"],
            "canonical_unchanged": before == storage.snapshot(),
            "journal_cleared": not (root / ".scl/transaction.json").exists(),
            "revision_unchanged": ModelService(root).execute("get_model_revision")["model_revision"] == new_revision,
        }
        result["peak_rss_mib"] = round(_peak_mib(), 1)

        if profiler:
            stats = pstats.Stats(profiler)
            rows = []
            for (filename, line, name), (cc, nc, tt, ct, _) in stats.stats.items():
                if "scl" in filename:
                    rows.append((ct, nc, f"{Path(filename).name}:{line}:{name}"))
            rows.sort(reverse=True)
            result["profile_top_cumulative"] = [
                {"function": fn, "calls": nc, "cumulative_ms": round(ct * 1000, 1)} for ct, nc, fn in rows[:20]
            ]
            by_name = {}
            for (filename, _, name), (cc, nc, tt, ct, _) in stats.stats.items():
                if "scl" in filename and name in {"digest", "canonical", "json_bytes", "load_model", "structural_findings", "normalize"}:
                    entry = by_name.setdefault(name, [0, 0.0])
                    entry[0] += nc
                    entry[1] += ct
            result["profile_hotspots"] = {k: {"calls": v[0], "cumulative_ms": round(v[1] * 1000, 1)} for k, v in by_name.items()}
    return result


def main(argv: list[str]) -> None:
    profile = "--profile" in argv
    sizes = [int(arg) for arg in argv if arg.isdigit()] or [225, 1000, 5000, 10000]
    if len(sizes) == 1 and "--child" in argv:
        print(json.dumps(run(sizes[0], profile)))
        return
    for size in sizes:
        args = [sys.executable, __file__, str(size), "--child"] + (["--profile"] if profile else [])
        completed = subprocess.run(args, cwd=ROOT, capture_output=True, text=True)
        if completed.returncode:
            print(json.dumps({"operations": size, "error": completed.stderr[-2000:]}))
        else:
            print(completed.stdout.strip())
        sys.stdout.flush()


if __name__ == "__main__":
    main(sys.argv[1:])
