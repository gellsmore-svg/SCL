"""Measure chronology growth and read cost over many real service commits.

Not a unit test. Run: python tests/chronology_benchmark.py [count] [local|foundation|classification]
Each commit goes through propose, approve and commit on the coherent example.
Local edits rotate over five records. The other modes edit one shared record or one classification.
Prints one JSON object with timings in milliseconds and sizes in bytes.
"""

from __future__ import annotations

import json
import sys
import tempfile
import time
from datetime import datetime, timedelta, timezone
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
sys.path.insert(0, str(HERE.parent / "src" / "tooling"))
from coherent_fixture import write_project  # noqa: E402
from scl.chronology import Journal  # noqa: E402
from scl.service import ModelService  # noqa: E402
from scl.storage import JsonStorage  # noqa: E402

TARGETS = ["requirement-book-local", "requirement-research-local", "requirement-worship-local",
           "requirement-delivery-local", "requirement-verification-local"]


FOUNDATION_TARGETS = ["requirement-shared-meaning"]


def main(count: int, target: str = "local") -> dict:
    if target not in {"local", "foundation", "classification"}:
        raise ValueError("Select local, foundation or classification")
    with tempfile.TemporaryDirectory() as tmp:
        root = Path(tmp) / "project"
        write_project(root)
        start = datetime(2026, 1, 1, tzinfo=timezone.utc)
        clock = {"now": start}
        service = ModelService(root, clock=lambda: clock["now"])
        model_bytes = sum(p.stat().st_size for p in (root / "knowledge").rglob("*.json") if "history" not in p.parts)
        if target == "classification":
            journal = Journal(JsonStorage(root), "classification")
            classification = service.execute("get_classification")["data"]
            document = classification["document"]
            revision = classification["revision"]
            labels = document["groups"][0]["labels"].copy()
            commit_ms = []
            for index in range(count):
                clock["now"] = start + timedelta(minutes=index)
                document["groups"][0]["labels"] = labels + [f"presentation-{index}"]
                began = time.perf_counter()
                result = service.execute("put_classification", document=document, expected_classification_revision=revision)
                assert result["status"] == "ok", result
                revision = result["data"]["revision"]
                commit_ms.append((time.perf_counter() - began) * 1000)
            clock["now"] = start + timedelta(days=30)
            service = ModelService(root, clock=lambda: clock["now"])
            history = journal.entries()
            assert len(history) == count
            oldest = service.execute("get_classification", as_of=start.isoformat())
            assert oldest["data"]["document"]["groups"][0]["labels"] == labels + ["presentation-0"], oldest
            size = sum(path.stat().st_size for path in journal.segments())
            tenth = max(1, count // 10)
            return {"commits": count, "target": target,
                    "classification_json_bytes_at_end": (root / "classification.json").stat().st_size,
                    "journal_bytes": size, "journal_bytes_per_commit": round(size / count),
                    "commit_ms_first_tenth_mean": round(sum(commit_ms[:tenth]) / tenth, 1),
                    "commit_ms_last_tenth_mean": round(sum(commit_ms[-tenth:]) / tenth, 1),
                    "historical_document_recovered": True}
        commit_ms = []
        for index in range(count):
            clock["now"] = start + timedelta(minutes=index)
            revision = service.execute("get_model_revision")["model_revision"]
            began = time.perf_counter()
            change = {"op": "update_record", "id": TARGETS[index % len(TARGETS)],
                      "patch": {"description": f"Edited meaning number {index} of this note."}}
            if target == "foundation":
                # Hot foundation edits: every commit changes shared meaning (#69).
                change = {"op": "update_record", "id": FOUNDATION_TARGETS[index % len(FOUNDATION_TARGETS)],
                          "foundation_change": True, "patch": {"description": f"Shared meaning, wording number {index}."}}
            proposal = service.execute("propose_change", title=f"Edit {index}", expected_revision=revision,
                                       origin="human-authored", author="benchmark", changes=[change])
            proposal_id = proposal["data"]["proposal_id"]
            service.execute("approve_change", proposal_id=proposal_id, identity="benchmark", expected_revision=revision)
            done = service.execute("commit_change", proposal_id=proposal_id, expected_revision=revision)
            assert done["status"] == "ok", done
            commit_ms.append((time.perf_counter() - began) * 1000)
        clock["now"] = start + timedelta(days=30)
        service = ModelService(root, clock=lambda: clock["now"])  # restart

        def timed(**params):
            began = time.perf_counter()
            result = service.execute("get_record", **params)
            assert result["status"] == "ok", result
            return round((time.perf_counter() - began) * 1000, 1)

        segments = Journal(JsonStorage(root)).segments()
        reads = {
            "current": timed(record_id="requirement-book-local"),
            "as_of_newest": timed(record_id="requirement-book-local", as_of=(start + timedelta(minutes=count - 1)).isoformat()),
            "as_of_middle": timed(record_id="requirement-book-local", as_of=(start + timedelta(minutes=count // 2)).isoformat()),
            "as_of_oldest": timed(record_id="requirement-book-local", as_of=start.isoformat()),
        }
        history = service.execute("get_history", limit=1)["data"]
        assert history["verified"] and history["transactions"] == count and not history["gaps"], history
        records = root / "knowledge" / "nodes" / "records.json"
        tenth = max(1, count // 10)
        return {
            "commits": count,
            "target": target,
            "revision_files": len(list((root / "revisions").glob("*.json"))) if (root / "revisions").is_dir() else 0,
            "model_bytes_at_start": model_bytes,
            "records_json_bytes_at_end": records.stat().st_size,
            "journal_bytes": sum(p.stat().st_size for p in segments),
            "journal_segments": len(segments),
            "journal_bytes_per_commit": round(sum(p.stat().st_size for p in segments) / count),
            "commit_ms_first_tenth_mean": round(sum(commit_ms[:tenth]) / tenth, 1),
            "commit_ms_last_tenth_mean": round(sum(commit_ms[-tenth:]) / tenth, 1),
            "read_ms": reads,
            "history_verified": history["verified"],
            "python": sys.version.split()[0],
        }


if __name__ == "__main__":
    print(json.dumps(main(int(sys.argv[1]) if len(sys.argv) > 1 else 2000, sys.argv[2] if len(sys.argv) > 2 else "local"), indent=2))
