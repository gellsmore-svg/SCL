"""Fourth coherence review, Slice D (#51): executed behaviour against a pinned contract.

The marker check in test_coherence_iteration stays as a retrieval regression.
This test runs separately authored implementations through an independently
maintained checker, with the bound read from each realisation's pinned
requirement. The expected answers come from the contract, never from the
implementation. Nothing here asserts the validator's own output.
"""

from __future__ import annotations

import hashlib
import json
import subprocess
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import test_coherence_iteration as iteration
from test_service import ROOT

BEHAVIOUR = ROOT / "tests" / "behaviour"
HARNESS = BEHAVIOUR / "run_verification.py"
V1 = BEHAVIOUR / "bounded_input_v1.py"
OFF_BY_ONE = BEHAVIOUR / "bounded_input_off_by_one.py"
V2 = BEHAVIOUR / "bounded_input_v2.py"
FOUNDATION = {"context": "foundation-shared", "kind": "foundation"}
ACCEPT_A = "Given an integer input, values up to and including 100 are accepted and 101 is rejected."
ACCEPT_B = "Given an integer input, values up to and including 120 are accepted and 121 is rejected."


class BehaviouralVerificationTests(unittest.TestCase):
    setUp = iteration.IterationTests.setUp
    tearDown = iteration.IterationTests.tearDown
    commit = iteration.IterationTests.commit
    propose = iteration.IterationTests.propose
    repin = iteration.IterationTests.repin
    tree = iteration.IterationTests.tree

    def run_check(self, realisation, implementation, requirement="requirement-input-bound"):
        completed = subprocess.run(
            [sys.executable, str(HARNESS), "--root", str(self.root), "--realisation", realisation,
             "--requirement", requirement, "--implementation", str(implementation)],
            capture_output=True, text=True, check=False,
        )
        self.assertTrue(completed.stdout.strip(), completed.stderr)
        return completed.returncode, json.loads(completed.stdout)

    def contract_a(self):
        added = self.commit(self.propose("Contract A: integer upper bound", [
            {"op": "add_record", "foundation_change": True, "record": {
                "id": "requirement-input-bound", "type": "Requirement", "name": "Integer input bound",
                "description": "The service shall accept an integer input only up to its declared maximum.",
                "status": "planned",
                "metadata": {"basis": "stated", "authority": FOUNDATION, "acceptance": ACCEPT_A,
                             "verification": {"check": "integer-upper-bound", "maximum": 100}},
            }},
            {"op": "add_relationship", "foundation_change": True, "relationship": {
                "type": "specifies", "from": "requirement-input-bound", "to": "model-shared",
                "rationale": "The input bound constrains the shared interaction."}},
            {"op": "add_relationship", "relationship": {
                "type": "depends_on", "from": "requirement-delivery-local", "to": "requirement-input-bound",
                "rationale": "Delivery implements the shared input bound."}},
            {"op": "add_relationship", "relationship": {
                "type": "depends_on", "from": "requirement-verification-local", "to": "requirement-input-bound",
                "rationale": "Verification checks the shared input bound independently."}},
        ])["data"]["proposal_id"])
        revision_a = added["data"]["foundation_revisions"]["after"]
        self.repin("realisation-delivery", revision_a, "exact")
        self.repin("realisation-verification", revision_a, "exact")
        return revision_a

    def test_behaviour_is_executed_against_the_pinned_contract(self):
        revision_a = self.contract_a()

        # Positive and negative controls against contract A.
        code, compliant = self.run_check("realisation-delivery", V1)
        self.assertEqual((code, compliant["result"]), (0, "pass"), compliant)
        self.assertEqual(compliant["revision"], revision_a)
        self.assertEqual(compliant["acceptance"], ACCEPT_A)
        self.assertEqual(compliant["mapping"], {"check": "integer-upper-bound", "maximum": 100})
        self.assertEqual(compliant["implementation"]["sha256"], hashlib.sha256(V1.read_bytes()).hexdigest())
        self.assertEqual(compliant["checker"]["sha256"],
                         hashlib.sha256((BEHAVIOUR / "bounds_checker.py").read_bytes()).hexdigest())
        self.assertEqual([case["input"] for case in compliant["cases"]], ["99", "100", "101", "1.5"])
        self.assertTrue(compliant["context"]["complete"])
        code, broken = self.run_check("realisation-delivery", OFF_BY_ONE)
        self.assertEqual((code, broken["result"]), (1, "fail"), broken)
        self.assertEqual([case["input"] for case in broken["cases"] if not case["pass"]], ["100"])
        self.assertEqual(next(case for case in broken["cases"] if case["input"] == "100")["observed"], "reject")
        baseline = self.run_check("realisation-verification", V1)[1]

        # Contract B: the foundation moves; both exact pins need triage.
        moved = self.commit(self.propose("Contract B: wider bound", [{
            "op": "update_record", "id": "requirement-input-bound", "foundation_change": True,
            "patch": {"metadata": {"acceptance": ACCEPT_B, "verification": {"check": "integer-upper-bound", "maximum": 120}}},
        }])["data"]["proposal_id"])
        revision_b = moved["data"]["foundation_revisions"]["after"]
        impact = self.service.execute("analyse_impact", record_id="requirement-input-bound", change_kind="revision")["data"]
        self.assertIn("realisation-delivery", impact["affected"])
        self.assertIn("realisation-verification", impact["affected"])
        self.assertFalse(impact["pins_rewritten"])

        # Old A is still reproducible: same revision, same context, same observations.
        code, again = self.run_check("realisation-verification", V1)
        self.assertEqual(code, 0, again)
        self.assertEqual((again["revision"], again["context"], again["cases"]),
                         (baseline["revision"], baseline["context"], baseline["cases"]))

        # Triage: delivery re-pins to B. Implementation A now fails; implementation B passes.
        self.repin("realisation-delivery", revision_b, "exact")
        code, stale = self.run_check("realisation-delivery", V1)
        self.assertEqual((code, stale["revision"], stale["mapping"]["maximum"]), (1, revision_b, 120), stale)
        self.assertEqual([case["input"] for case in stale["cases"] if not case["pass"]], ["119", "120"])
        code, updated = self.run_check("realisation-delivery", V2)
        self.assertEqual((code, updated["result"]), (0, "pass"), updated)
        # Verification, still at A, independently catches implementation B.
        code, caught = self.run_check("realisation-verification", V2)
        self.assertEqual((code, caught["revision"]), (1, revision_a), caught)
        self.assertEqual([case["input"] for case in caught["cases"] if not case["pass"]], ["101"])

        # An unrelated local edit elsewhere leaves verification's context and result unchanged.
        self.commit(self.propose("Unrelated research note", [{
            "op": "update_record", "id": "requirement-research-local",
            "patch": {"description": "A research note edited after the verification pin."},
        }])["data"]["proposal_id"])
        code, unaffected = self.run_check("realisation-verification", V1)
        self.assertEqual(code, 0, unaffected)
        self.assertEqual(unaffected["context"], baseline["context"])

        # The harness only reads: running it leaves every file unchanged.
        before_runs = self.tree()
        self.run_check("realisation-delivery", V2)
        self.assertEqual(self.tree(), before_runs)

    def test_unresolved_pin_and_unmapped_requirement_do_not_run(self):
        self.contract_a()
        code, unmapped = self.run_check("realisation-delivery", V1, requirement="requirement-shared-meaning")
        self.assertEqual((code, unmapped["result"]), (4, "no-checker"), unmapped)
        self.assertNotIn("cases", unmapped)
        self.repin("realisation-delivery", "f" * 64, "exact")
        code, unresolved = self.run_check("realisation-delivery", V1)
        self.assertEqual((code, unresolved["result"]), (3, "unresolved"), unresolved)
        self.assertEqual(unresolved["findings"][0]["rule"], "revision.unavailable")
        self.assertNotIn("cases", unresolved)


if __name__ == "__main__":
    unittest.main()
