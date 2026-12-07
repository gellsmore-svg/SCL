"""Chronology-first step 4 (#62, #51): executed behaviour against criteria chosen by date or export.

Delivery and verification reference the shared foundation without pins.
Delivery follows current meaning; verification keeps the date it chose, in
its own workflow, not in the model. A separately authored implementation is
run through an independently maintained checker, with the bound read from the
requirement at that time. Expected answers come from the criteria, never from
the implementation. Nothing here asserts the validator's own output.
"""

from __future__ import annotations

import hashlib
import json
import shutil
import subprocess
import sys
import tempfile
import unittest
from datetime import datetime, timezone
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from coherent_fixture import write_project
from test_service import ROOT

from scl.baseline import export_digest, verify_export
from scl.service import ModelService

UTC = timezone.utc
BEHAVIOUR = ROOT / "tests" / "behaviour"
HARNESS = BEHAVIOUR / "run_verification.py"
CHECKER = BEHAVIOUR / "bounds_checker.py"
V1 = BEHAVIOUR / "bounded_input_v1.py"
OFF_BY_ONE = BEHAVIOUR / "bounded_input_off_by_one.py"
V2 = BEHAVIOUR / "bounded_input_v2.py"
FOUNDATION = {"context": "foundation-shared", "kind": "foundation"}
ACCEPT_A = "Given an integer input, values up to and including 100 are accepted and 101 is rejected."
ACCEPT_B = "Given an integer input, values up to and including 120 are accepted and 121 is rejected."
# Verification's own choice, kept in its workflow: the criteria as of this time.
VERIFICATION_DATE = "2026-12-07T10:30:00Z"


def at(hour, minute=0):
    return datetime(2026, 12, 7, hour, minute, tzinfo=UTC)


class Clock:
    now = at(9)

    def __call__(self):
        return self.now


class BehaviouralVerificationTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name) / "project"
        write_project(self.root)
        self.clock = Clock()
        self.service = ModelService(self.root, clock=self.clock)

    def tearDown(self):
        self.tmp.cleanup()

    def change(self, title, changes, when):
        self.clock.now = when
        revision = self.service.execute("get_model_revision")["model_revision"]
        proposed = self.service.execute("propose_change", title=title, changes=changes, expected_revision=revision,
                                        origin="human-authored", author="test")
        self.assertEqual(proposed["data"]["validation_status"], "valid", proposed)
        pid = proposed["data"]["proposal_id"]
        self.service.execute("approve_change", proposal_id=pid, identity="test-reviewer", expected_revision=revision)
        committed = self.service.execute("commit_change", proposal_id=pid, expected_revision=revision)
        self.assertEqual(committed["status"], "ok", committed)
        return committed["data"]

    def run_check(self, *, implementation, realisation=None, as_of=None, export=None,
                  requirement="requirement-input-bound", harness=HARNESS, cwd=None):
        command = [sys.executable, str(harness), "--requirement", requirement, "--implementation", str(implementation)]
        if export is not None:
            command += ["--export", str(export)]
        else:
            command += ["--root", str(self.root), "--realisation", realisation]
            if as_of:
                command += ["--as-of", as_of]
        completed = subprocess.run(command, capture_output=True, text=True, check=False, cwd=cwd,
                                   env={"PYTHONPATH": str(ROOT / "src" / "tooling"), "PATH": "/usr/bin:/bin"})
        self.assertTrue(completed.stdout.strip(), completed.stderr)
        return completed.returncode, json.loads(completed.stdout)

    def contracts(self):
        """Ordinary references; contract A at 10:00; delivery and verification consume it."""
        unpin = []
        for realisation in ("realisation-delivery", "realisation-verification"):
            unpin += [{"op": "remove_relationship", "id": f"{realisation}-references-foundation-shared",
                       "reason": "Ordinary references; each consumer chooses its own time."},
                      {"op": "add_relationship", "relationship": {
                          "type": "references", "from": realisation, "to": "foundation-shared",
                          "rationale": "The consumer uses the shared contract as it evolves."}}]
        self.change("Ordinary references", unpin, at(9))
        self.change("Contract A: integer upper bound", [
            {"op": "add_record", "foundation_change": True, "record": {
                "id": "requirement-input-bound", "type": "Requirement", "name": "Integer input bound",
                "description": "The service shall accept an integer input only up to its declared maximum.",
                "status": "planned",
                "metadata": {"basis": "stated", "authority": FOUNDATION, "acceptance": ACCEPT_A,
                             "verification": {"check": "integer-upper-bound", "maximum": 100}}}},
            {"op": "add_relationship", "foundation_change": True, "relationship": {
                "type": "specifies", "from": "requirement-input-bound", "to": "model-shared",
                "rationale": "The input bound constrains the shared interaction."}},
            {"op": "add_relationship", "relationship": {
                "type": "depends_on", "from": "requirement-delivery-local", "to": "requirement-input-bound",
                "rationale": "Delivery implements the shared input bound."}},
            {"op": "add_relationship", "relationship": {
                "type": "depends_on", "from": "requirement-verification-local", "to": "requirement-input-bound",
                "rationale": "Verification checks the shared input bound independently."}},
        ], at(10))
        self.clock.now = at(10, 45)

    def contract_b(self):
        self.change("Contract B: wider bound", [{
            "op": "update_record", "id": "requirement-input-bound", "foundation_change": True,
            "patch": {"metadata": {"acceptance": ACCEPT_B, "verification": {"check": "integer-upper-bound", "maximum": 120}}},
        }], at(11))
        self.clock.now = at(12)

    def test_behaviour_is_executed_against_criteria_chosen_by_date(self):
        self.contracts()
        # Positive and negative controls against contract A.
        code, compliant = self.run_check(realisation="realisation-delivery", implementation=V1)
        self.assertEqual((code, compliant["result"]), (0, "pass"), compliant)
        self.assertEqual(compliant["acceptance"], ACCEPT_A)
        self.assertEqual(compliant["mapping"], {"check": "integer-upper-bound", "maximum": 100})
        self.assertEqual(compliant["implementation"]["sha256"], hashlib.sha256(V1.read_bytes()).hexdigest())
        self.assertEqual(compliant["checker"]["sha256"], hashlib.sha256(CHECKER.read_bytes()).hexdigest())
        self.assertEqual([case["input"] for case in compliant["cases"]], ["99", "100", "101", "1.5"])
        self.assertEqual((compliant["model"]["time"]["mode"], compliant["model"]["time"]["transaction"]), ("current", 2))
        code, broken = self.run_check(realisation="realisation-delivery", implementation=OFF_BY_ONE)
        self.assertEqual((code, broken["result"]), (1, "fail"), broken)
        self.assertEqual([case["input"] for case in broken["cases"] if not case["pass"]], ["100"])
        self.assertEqual(next(case for case in broken["cases"] if case["input"] == "100")["observed"], "reject")
        code, baseline = self.run_check(realisation="realisation-verification", implementation=V1, as_of=VERIFICATION_DATE)
        self.assertEqual(code, 0, baseline)
        self.assertEqual(baseline["model"]["time"]["bound"], "2026-12-07T10:30:00.000000Z")
        self.assertEqual(baseline["model"]["time"]["transaction"], 2)

        # Contract B: the foundation moves. No reference is edited; both consumers are exposed.
        links = (self.root / "knowledge/relationships/links.json").read_bytes()
        self.contract_b()
        self.assertEqual((self.root / "knowledge/relationships/links.json").read_bytes(), links)
        impact = self.service.execute("analyse_impact", record_id="requirement-input-bound", change_kind="revision")["data"]
        self.assertTrue({"realisation-delivery", "realisation-verification"} <= set(impact["affected"]), impact)

        # Delivery follows current meaning: implementation A now fails, implementation B passes.
        code, stale = self.run_check(realisation="realisation-delivery", implementation=V1)
        self.assertEqual((code, stale["mapping"]["maximum"], stale["model"]["time"]["transaction"]), (1, 120, 3), stale)
        self.assertEqual([case["input"] for case in stale["cases"] if not case["pass"]], ["119", "120"])
        code, updated = self.run_check(realisation="realisation-delivery", implementation=V2)
        self.assertEqual((code, updated["result"]), (0, "pass"), updated)

        # Verification, at its own date, reproduces A after B and independently catches B.
        code, again = self.run_check(realisation="realisation-verification", implementation=V1, as_of=VERIFICATION_DATE)
        self.assertEqual(code, 0, again)
        self.assertEqual((again["model"], again["cases"], again["mapping"]), (baseline["model"], baseline["cases"], baseline["mapping"]))
        code, caught = self.run_check(realisation="realisation-verification", implementation=V2, as_of=VERIFICATION_DATE)
        self.assertEqual((code, caught["mapping"]["maximum"]), (1, 100), caught)
        self.assertEqual([case["input"] for case in caught["cases"] if not case["pass"]], ["101"])

        # An unrelated local edit leaves verification's dated result unchanged.
        self.change("Unrelated research note", [{"op": "update_record", "id": "requirement-research-local",
                                                 "patch": {"description": "A research note edited later."}}], at(12, 30))
        code, unaffected = self.run_check(realisation="realisation-verification", implementation=V1, as_of=VERIFICATION_DATE)
        self.assertEqual((code, unaffected["model"]), (0, baseline["model"]))

        # The harness and the reads write nothing.
        tree = {p: p.read_bytes() for p in self.root.rglob("*") if p.is_file() and p.name != "lock"}
        self.run_check(realisation="realisation-delivery", implementation=V2)
        self.run_check(realisation="realisation-verification", implementation=V2, as_of=VERIFICATION_DATE)
        self.assertEqual({p: p.read_bytes() for p in self.root.rglob("*") if p.is_file() and p.name != "lock"}, tree)

    def test_an_export_runs_outside_the_checkout_and_project(self):
        self.contracts()
        self.contract_b()
        exported = self.service.execute("export_model", realisation="realisation-verification", as_of=VERIFICATION_DATE)
        self.assertEqual(exported["status"], "ok", exported)
        document = exported["data"]
        self.assertEqual((document["scope"]["kind"], document["time"]["transaction"]), ("realisation", 2))
        self.assertEqual(verify_export(document)["verified"], True)
        again = self.service.execute("export_model", realisation="realisation-verification", as_of=VERIFICATION_DATE)["data"]
        self.assertEqual(again, document)

        # A separate directory: the export, the consumer's harness, checker and implementations. No project.
        with tempfile.TemporaryDirectory() as elsewhere:
            consumer = Path(elsewhere)
            for path in (HARNESS, CHECKER, V1, V2):
                shutil.copy(path, consumer / path.name)
            (consumer / "criteria-a.json").write_text(json.dumps(document), encoding="utf-8")
            shutil.rmtree(self.root)
            code, passed = self.run_check(implementation=consumer / V1.name, export=consumer / "criteria-a.json",
                                          harness=consumer / HARNESS.name, cwd=consumer)
            self.assertEqual((code, passed["result"]), (0, "pass"), passed)
            self.assertEqual(passed["model"]["export"]["digest"], document["digest"])
            self.assertEqual(passed["model"]["export"]["time"]["transaction"], 2)
            self.assertEqual(passed["mapping"]["maximum"], 100)
            code, failed = self.run_check(implementation=consumer / V2.name, export=consumer / "criteria-a.json",
                                          harness=consumer / HARNESS.name, cwd=consumer)
            self.assertEqual((code, failed["result"]), (1, "fail"), failed)
            # A tampered export is refused before anything runs.
            tampered = json.loads((consumer / "criteria-a.json").read_text())
            next(r for r in tampered["records"] if r["id"] == "requirement-input-bound")["metadata"]["verification"]["maximum"] = 120
            (consumer / "tampered.json").write_text(json.dumps(tampered), encoding="utf-8")
            code, refused = self.run_check(implementation=consumer / V2.name, export=consumer / "tampered.json",
                                           harness=consumer / HARNESS.name, cwd=consumer)
            self.assertEqual((code, refused["result"]), (3, "unverified"), refused)
            self.assertNotIn("cases", refused)

    def test_whole_model_export_is_validated_and_reproducible(self):
        self.contracts()
        self.contract_b()
        whole = self.service.execute("export_model", as_of=VERIFICATION_DATE)["data"]
        from unittest.mock import patch
        with patch("subprocess.run", side_effect=AssertionError("portable verification must not run a command")):
            report = verify_export(whole)
        self.assertEqual((report["verified"], report["problems"]), (True, []))
        record = next(r for r in whole["records"] if r["id"] == "requirement-input-bound")
        self.assertEqual(record["metadata"]["acceptance"], ACCEPT_A)
        self.assertEqual(whole["interpretation"]["version"], "2.1.0")
        current = self.service.execute("export_model")["data"]
        self.assertNotEqual(current["digest"], whole["digest"])
        broken = json.loads(json.dumps(whole))
        broken["records"].append(dict(broken["records"][0]))
        broken["digest"] = export_digest(broken)
        self.assertIn("record ids repeat", verify_export(broken)["problems"])

    def test_export_rejects_inconsistent_selected_data_after_rehashing(self):
        from copy import deepcopy

        self.contracts()
        document = self.service.execute("export_model", realisation="realisation-verification")["data"]

        def refused(change, expected):
            candidate = deepcopy(document)
            change(candidate)
            candidate["digest"] = export_digest(candidate)
            report = verify_export(candidate)
            self.assertFalse(report["verified"], report)
            self.assertIn(expected, " ".join(report["problems"]))

        source = {"alias": "basis", "path": "basis.md", "ref": "fixture", "status": "current",
                  "sha256": hashlib.sha256(b"expected").hexdigest(), "content_base64": "b3RoZXI="}
        refused(lambda doc: doc["sources"].append(source), "does not match")
        refused(lambda doc: doc["sources"].append(source | {"path": "../basis.md"}), "unsafe source path")
        refused(lambda doc: doc["sources"].append(source | {"path": "/basis.md"}), "unsafe source path")
        refused(lambda doc: doc["sources"].append(source | {"content_base64": "!bad"}), "source basis")
        refused(lambda doc: doc["interpretation"].update(digest="0" * 64), "interpretation")
        refused(lambda doc: doc["relationships"][0].update(to="requirement-elsewhere"), "endpoint")
        refused(lambda doc: doc["relationships"].pop(), "context identity")
        refused(lambda doc: doc.update(scope=[]), "scope")

    def test_unresolved_incomplete_and_unmapped_contexts_do_not_run(self):
        self.contracts()
        code, unmapped = self.run_check(realisation="realisation-delivery", implementation=V1, requirement="requirement-shared-meaning")
        self.assertEqual((code, unmapped["result"]), (4, "no-checker"), unmapped)
        self.assertNotIn("cases", unmapped)
        code, early = self.run_check(realisation="realisation-delivery", implementation=V1, as_of="2026-12-07T08:00:00Z")
        self.assertEqual((code, early["result"]), (3, "unresolved"), early)
        self.assertEqual(early["findings"][0]["rule"], "history.unavailable")
        # A cited source whose bytes no longer match makes the dated context incomplete: no run, no export.
        (self.root / "docs").mkdir(exist_ok=True)
        source = self.root / "docs" / "spec.md"
        source.write_text("# Spec\n\nThe input bound.\n", encoding="utf-8")
        changes = [{"op": "declare_source", "source": {"alias": "spec", "path": "docs/spec.md", "ref": "spec-v1"}}]
        for node in json.loads((self.root / "knowledge/nodes/records.json").read_text()):
            if node["type"] in {"Intent", "Outcome", "Model", "Requirement"}:
                change = {"op": "update_record", "id": node["id"], "patch": {"metadata": {"evidence": ["spec:docs/spec.md#Spec"]}}}
                if node.get("metadata", {}).get("authority", {}).get("kind") == "foundation":
                    change["foundation_change"] = True
                changes.append(change)
        self.change("Cite the spec", changes, at(10, 50))
        self.clock.now = at(12)
        dated = "2026-12-07T10:55:00Z"
        self.assertEqual(self.run_check(realisation="realisation-verification", implementation=V1, as_of=dated)[0], 0)
        source.write_text("# Spec\n\nRewritten.\n", encoding="utf-8")
        code, incomplete = self.run_check(realisation="realisation-verification", implementation=V1, as_of=dated)
        self.assertEqual((code, incomplete["result"]), (3, "incomplete"), incomplete)
        self.assertIn("source:spec", incomplete["model"]["unavailable"])
        self.assertNotIn("cases", incomplete)
        refused = self.service.execute("export_model", realisation="realisation-verification", as_of=dated)
        self.assertEqual(refused["findings"][0]["rule"], "export.incomplete")


if __name__ == "__main__":
    unittest.main()
