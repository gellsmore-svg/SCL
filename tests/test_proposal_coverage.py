"""#77: recursive intent coverage for an open proposal, before it is committed.

The first proposal on an empty model is when a reviewer most needs coverage.
get_intent_coverage with proposal_id computes it on the candidate in memory:
it equals the coverage after commit, and nothing is written.
"""

from __future__ import annotations

import hashlib
import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from federation_fixture import SCHEMA
from test_service import ROOT

from scl.service import ModelService


def scaffold(root: Path) -> None:
    """The minimal empty 2.1.0 project, as a product repository bootstraps it."""
    for relative, value in {"imk.json": {"expect": [], "metamodel": "iomr-evolved", "metamodelVersion": "2.1.0",
                                         "model": "knowledge", "model_id": "empty-product", "sources": []},
                            "knowledge/nodes/records.json": [], "knowledge/relationships/links.json": []}.items():
        path = root / relative
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps(value, indent=2) + "\n", encoding="utf-8")
    (root / "knowledge" / "metamodel.json").write_bytes(SCHEMA.read_bytes())
    (root / "meta").mkdir()
    (root / "meta" / "open-questions.md").write_text(
        "# Open questions\n\nThis is the only independent list. Refer to a question by its ID.\n", encoding="utf-8")


def record(rid, kind, name, **extra):
    metadata = {"basis": "stated", **{k: v for k, v in extra.items() if k not in {"interaction", "status"}}}
    body = {"id": rid, "type": kind, "name": name, "description": f"{name}.", "status": extra.get("status", "planned"),
            "metadata": metadata}
    if "interaction" in extra:
        body["interaction"] = extra["interaction"]
    return {"op": "add_record", "record": body}


def link(kind, source, target):
    return {"op": "add_relationship", "relationship": {"type": kind, "from": source, "to": target,
                                                        "rationale": "This link states the product's own structure."}}


def first_proposal(leaf_gap=False):
    changes = [record("system-consumer", "System", "Consumer system"), record("system-engine", "System", "Engine system"),
               record("intent-root", "Intent", "Root purpose"), record("intent-left", "Intent", "Left purpose"),
               record("intent-right", "Intent", "Right purpose", **({"gaps": "Outcome unknown.", "status": "partial"} if leaf_gap else {})),
               link("refines", "intent-left", "intent-root"), link("refines", "intent-right", "intent-root")]
    for slug in (("left",) if leaf_gap else ("left", "right")):
        changes += [record(f"outcome-{slug}", "Outcome", f"{slug} realised", measure=f"{slug} can be inspected."),
                    record(f"model-{slug}", "Model", f"{slug} interaction", interaction=["system-system"]),
                    record(f"requirement-{slug}", "Requirement", f"{slug} constraint", acceptance=f"Given {slug}, it is checked."),
                    link("delivers", f"outcome-{slug}", f"intent-{slug}"), link("serves", f"model-{slug}", f"outcome-{slug}"),
                    link("specifies", f"requirement-{slug}", f"model-{slug}"),
                    link("involves", f"model-{slug}", "system-consumer"), link("involves", f"model-{slug}", "system-engine")]
    return changes


class ProposalCoverageTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name) / "product"
        scaffold(self.root)
        self.service = ModelService(self.root)

    def tearDown(self):
        self.tmp.cleanup()

    def propose(self, changes):
        revision = self.service.execute("get_model_revision")["model_revision"]
        result = self.service.execute("propose_change", title="First product model", changes=changes, expected_revision=revision,
                                      origin="ai-inferred", author="test")
        self.assertEqual(result["status"], "ok", result)
        return result["data"]

    def coverage(self, **params):
        result = self.service.execute("get_intent_coverage", limit=100, **params)
        self.assertEqual(result["status"], "ok", result)
        return result["data"]

    def tree(self):
        return {str(p.relative_to(self.root)): hashlib.sha256(p.read_bytes()).hexdigest()
                for p in sorted(self.root.rglob("*")) if p.is_file() and p.name != "lock"}

    def test_proposal_coverage_equals_coverage_after_commit_and_writes_nothing(self):
        proposed = self.propose(first_proposal())
        self.assertEqual(self.coverage()["intents"]["total"], 0)
        before = self.tree()
        candidate = self.coverage(proposal_id=proposed["proposal_id"])
        self.assertEqual(self.tree(), before)
        self.assertEqual(candidate["proposal"], {"proposal_id": proposed["proposal_id"], "proposal_revision": proposed["proposal_revision"],
                                                 "state": "proposed", "candidate_valid": True, "candidate_findings": 0})
        self.assertEqual(candidate["time"]["mode"], "proposal")
        rows = {row["id"]: row for row in candidate["intents"]["items"]}
        self.assertEqual((rows["intent-root"]["coverage"], rows["intent-root"]["traceable"]), ("descendant", True))
        # Until it is committed, the proposal itself blocks readiness (#78).
        self.assertFalse(rows["intent-root"]["product_ready"])
        self.assertTrue(all(b["kind"] == "uncommitted" for b in rows["intent-root"]["blockers"]))
        revision = self.service.execute("get_model_revision")["model_revision"]
        self.service.execute("approve_change", proposal_id=proposed["proposal_id"], identity="test-reviewer", expected_revision=revision)
        self.assertEqual(self.service.execute("commit_change", proposal_id=proposed["proposal_id"], expected_revision=revision)["status"], "ok")
        # Coverage and traceability are the same after commit; only the uncommitted blockers go.
        strip = lambda items: [{k: v for k, v in row.items() if k not in {"blockers", "product_ready"}} for row in items]
        committed = self.coverage()["intents"]["items"]
        self.assertEqual(strip(committed), strip(candidate["intents"]["items"]))
        self.assertTrue(all(row["product_ready"] and not row["blockers"] for row in committed))

    def test_an_incomplete_candidate_is_reported_with_its_validity(self):
        changes = first_proposal()
        changes = [c for c in changes if not (c["op"] == "add_relationship" and c["relationship"]["to"] == "intent-right"
                                              and c["relationship"]["type"] == "delivers")]
        proposed = self.propose(changes)
        candidate = self.coverage(proposal_id=proposed["proposal_id"])
        self.assertFalse(candidate["proposal"]["candidate_valid"])
        self.assertGreater(candidate["proposal"]["candidate_findings"], 0)
        rows = {row["id"]: row for row in candidate["intents"]["items"]}
        self.assertEqual(rows["intent-root"]["uncovered_leaves"], ["intent-right"])
        self.assertFalse(rows["intent-root"]["product_ready"])
        gap = self.propose(first_proposal(leaf_gap=True))
        rows = {row["id"]: row for row in self.coverage(proposal_id=gap["proposal_id"])["intents"]["items"]}
        self.assertEqual(rows["intent-root"]["declared_gaps"], {"intent-right": "Outcome unknown."})

    def test_stale_closed_and_dated_requests_are_refused(self):
        proposed = self.propose(first_proposal())
        self.assertEqual(self.service.execute("get_intent_coverage", proposal_id=proposed["proposal_id"], as_of="2026-12-07")["findings"][0]["rule"],
                         "history.scope")
        other = self.propose([{"op": "add_question", "question": {
            "Question": "Which purpose comes first?", "Context": "A change that moves the live model on.", "Raised by": "test",
            "Date raised": "2026-12-07", "Risk Level": "Low", "Owner": "test", "Blocks": "nothing",
            "Evidence": "none yet"}}])
        revision = self.service.execute("get_model_revision")["model_revision"]
        self.service.execute("approve_change", proposal_id=other["proposal_id"], identity="test-reviewer", expected_revision=revision)
        self.service.execute("commit_change", proposal_id=other["proposal_id"], expected_revision=revision)
        stale = self.service.execute("get_intent_coverage", proposal_id=proposed["proposal_id"])
        self.assertEqual(stale["findings"][0]["rule"], "revision.conflict")
        closed = self.service.execute("get_intent_coverage", proposal_id=other["proposal_id"])
        self.assertEqual(closed["findings"][0]["rule"], "proposal.state")
        missing = self.service.execute("get_intent_coverage", proposal_id="proposal-000000000000000000000000")
        self.assertEqual(missing["findings"][0]["rule"], "proposal.missing")

    def test_cli_matches_the_service(self):
        proposed = self.propose(first_proposal())
        service = self.service.execute("get_intent_coverage", proposal_id=proposed["proposal_id"])
        self.assertEqual(service["status"], "ok", service)
        completed = subprocess.run([sys.executable, "-m", "scl", "api", "get_intent_coverage", "--json",
                                    json.dumps({"proposal_id": proposed["proposal_id"]})], cwd=self.root, capture_output=True,
                                   text=True, check=False, env={"PYTHONPATH": str(ROOT / "src" / "tooling"), "PATH": "/usr/bin:/bin"})
        self.assertEqual(json.loads(completed.stdout)["data"], service["data"])


if __name__ == "__main__":
    unittest.main()
