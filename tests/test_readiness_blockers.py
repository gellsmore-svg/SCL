"""#78: product readiness lists its blockers instead of following traceability alone.

traceable keeps the earlier meaning (every leaf has a traceable Outcome, no
declared gap, no cycle). product_ready additionally needs no unresolved open
question naming a record in the subtree's chain, and no uncommitted change
in a preview. Informational entity labels are not blockers.
"""

from __future__ import annotations

import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from test_proposal_coverage import first_proposal, scaffold
from test_service import ROOT  # noqa: F401

from scl.service import ModelService


def question(blocks, risk="High"):
    return {"op": "add_question", "question": {
        "Question": "Is the right purpose stated?", "Context": "Review before realisation.", "Raised by": "review",
        "Date raised": "2026-12-07", "Risk Level": risk, "Owner": "product owner", "Blocks": blocks, "Evidence": "review notes"}}


class ReadinessBlockerTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name) / "product"
        scaffold(self.root)
        self.service = ModelService(self.root)

    def tearDown(self):
        self.tmp.cleanup()

    def propose(self, changes, title="Change"):
        revision = self.service.execute("get_model_revision")["model_revision"]
        result = self.service.execute("propose_change", title=title, changes=changes, expected_revision=revision,
                                      origin="ai-inferred", author="test")
        self.assertEqual(result["data"]["validation_status"], "valid", result)
        return result["data"]["proposal_id"]

    def commit(self, proposal_id):
        revision = self.service.execute("get_model_revision")["model_revision"]
        self.service.execute("approve_change", proposal_id=proposal_id, identity="test-reviewer", expected_revision=revision)
        self.assertEqual(self.service.execute("commit_change", proposal_id=proposal_id, expected_revision=revision)["status"], "ok")

    def root_row(self, **params):
        result = self.service.execute("get_intent_coverage", intent=None, limit=100, **params)
        self.assertEqual(result["status"], "ok", result)
        return next(row for row in result["data"]["intents"]["items"] if row["id"] == "intent-root")

    def test_an_uncommitted_proposal_blocks_readiness_until_committed(self):
        proposal_id = self.propose(first_proposal())
        candidate = self.root_row(proposal_id=proposal_id)
        self.assertTrue(candidate["traceable"])
        self.assertFalse(candidate["product_ready"])
        self.assertIn({"kind": "uncommitted", "id": "requirement-right", "proposal": proposal_id}, candidate["blockers"])
        self.assertIn({"kind": "uncommitted", "id": "intent-root", "proposal": proposal_id}, candidate["blockers"])
        self.commit(proposal_id)
        committed = self.root_row()
        self.assertEqual((committed["traceable"], committed["product_ready"], committed["blockers"]), (True, True, []))

    def test_optional_labels_do_not_gate_integrated_records(self):
        changes = first_proposal()
        labels = {"intent-root": "under-review", "requirement-right": "proposed",
                  "model-right": "partial", "outcome-left": "implemented"}
        for change in changes:
            if change["op"] == "add_record":
                record = change["record"]
                if record["id"] in labels:
                    record["status"] = labels[record["id"]]
                else:
                    record.pop("status", None)
        self.commit(self.propose(changes))
        row = self.root_row()
        self.assertTrue(row["product_ready"])
        self.assertEqual(row["blockers"], [])
        for rid, label in labels.items():
            record = self.service.execute("get_record", record_id=rid)["data"]["record"]
            self.assertEqual(record["status"], label)
        self.assertNotIn("status", self.service.execute("get_record", record_id="intent-left")["data"]["record"])
        self.commit(self.propose([{"op": "update_record", "id": "intent-root", "patch": {"status": None}}]))
        self.assertNotIn("status", self.service.execute("get_record", record_id="intent-root")["data"]["record"])
        self.assertTrue(self.root_row()["product_ready"])

    def test_an_unresolved_question_naming_a_record_in_the_chain_blocks(self):
        self.commit(self.propose(first_proposal(), "First model"))
        self.commit(self.propose([question("requirement-right, and the wider rollout")], "Raise a question"))
        row = self.root_row()
        self.assertTrue(row["traceable"])
        self.assertFalse(row["product_ready"])
        self.assertEqual(row["blockers"], [{"kind": "open-question", "id": "OQ-001", "record": "requirement-right"}])
        left = next(r for r in self.service.execute("get_intent_coverage", intent="intent-left")["data"]["intents"]["items"]
                    if r["id"] == "intent-left")
        self.assertEqual((left["product_ready"], left["blockers"]), (True, []))
        # Free text that names no record in the chain blocks nothing; a resolved question no longer blocks.
        self.commit(self.propose([question("the deployment plan", "Low")], "Unrelated question"))
        self.assertEqual(len(self.root_row()["blockers"]), 1)
        self.commit(self.propose([{"op": "update_question", "id": "OQ-001",
                                   "patch": {"Status": "resolved", "Resolution": "The purpose is right as stated."}}], "Resolve"))
        self.assertEqual((self.root_row()["product_ready"], self.root_row()["blockers"]), (True, []))

    def test_declared_gaps_are_listed_as_blockers(self):
        proposal_id = self.propose(first_proposal(leaf_gap=True))
        row = self.root_row(proposal_id=proposal_id)
        self.assertFalse(row["traceable"])
        self.assertIn({"kind": "declared-gap", "id": "intent-right"}, row["blockers"])


if __name__ == "__main__":
    unittest.main()
