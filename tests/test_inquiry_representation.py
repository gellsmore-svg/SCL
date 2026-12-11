"""A deferred synthetic inquiry represented by existing IOMR relationships."""
import json
from pathlib import Path
import shutil
import tempfile
import unittest

from coherent_fixture import write_project

from scl.approval import ReviewerApproval
from scl.domain import relationship
from scl.governance import verify_transition
from scl.service import ModelService
from scl.storage import json_bytes


class InquiryRepresentationTests(unittest.TestCase):
    def test_direction_reliance_and_reopening_use_existing_model_primitives(self):
        with tempfile.TemporaryDirectory() as directory:
            base, candidate = Path(directory) / "base", Path(directory) / "candidate"
            write_project(base)
            # This fixture proves current IOMR relationships, without legacy pins.
            links = base / "knowledge/relationships/links.json"
            relationships = json.loads(links.read_bytes())
            for edge in relationships:
                edge.pop("pin", None)
            links.write_bytes(json_bytes(relationships))
            shutil.copytree(base, candidate)
            service = ModelService(candidate, approval=ReviewerApproval())

            def run(operation, **params):
                result = service.execute(operation, **params)
                self.assertEqual(result["status"], "ok", result)
                return result

            def add(kind, name, description, **metadata):
                return {"op": "add_record", "record": {
                    "id": f"{kind.lower()}-{name}", "name": name.replace("-", " "),
                    "type": kind, "description": description, "metadata": {"basis": "stated", **metadata},
                }}

            def link(kind, source, target, rationale):
                return {"op": "add_relationship", "relationship": relationship(kind, source, target, rationale)}

            report = "Null result: two proposed explanations produced the same reading in the first method."
            hypothesis = "A weaker effect could explain the reading under higher resolution."
            changes = [
                add("Proposition", "unresolved-effect", hypothesis, epistemic={
                    "statement_type": "hypothesis", "adoption": "undetermined",
                    "warrants": [{"kind": "unresolved", "grounds": [],
                                  "rationale": "The recorded measurement cannot discriminate the alternatives."}],
                    "attribution": ["proposition-null-result"],
                }),
                add("Proposition", "null-result", report),
                add("Requirement", "retain-alternatives",
                    "The research interaction shall retain both candidate explanations and the null result.",
                    acceptance="Both alternatives and the first measurement are recoverable after deferral."),
                add("Requirement", "discriminating-method",
                    "The research interaction shall require an independently verified method that could distinguish the alternatives.",
                    acceptance="Calibration establishes distinguishable readings for each explanation."),
                add("Decision", "defer-effect",
                    "Defer this inquiry until the new method can discriminate the alternatives.",
                    authority={"kind": "realisation", "context": "realisation-research"}),
                add("Requirement", "limit-reliance",
                    "The publication interaction shall preserve the unresolved status unless independent supporting grounds become available.",
                    acceptance="The publication does not present the unresolved hypothesis as its explanation."),
                link("specifies", "requirement-retain-alternatives", "model-research",
                     "The research interaction retains useful learning without an adopted explanation."),
                link("specifies", "requirement-discriminating-method", "model-research",
                     "The research purpose sets a directional condition for further work."),
                link("specifies", "requirement-limit-reliance", "model-book",
                     "The publication has different consequences from exploring a hypothesis."),
                link("constrains", "decision-defer-effect", "model-research",
                     "This recorded deferral applies to the research interaction."),
                link("depends_on", "decision-defer-effect", "requirement-discriminating-method",
                     "Reconsideration depends on a method able to distinguish the candidates."),
                link("depends_on", "decision-defer-effect", "proposition-null-result",
                     "The failed discrimination explains the decision to defer consideration."),
                {"op": "add_question", "question": {"ID": "OQ-001",
                   "Question": "What new measurement would distinguish the two explanations?",
                   "Context": "Synthetic research case with a null result.", "Raised by": "Synthetic fixture",
                   "Date raised": "2026-12-09", "Risk Level": "Low", "Owner": "Synthetic author",
                   "Blocks": "Reconsideration of decision-defer-effect.", "Evidence": "proposition-null-result"}},
            ]
            initial = run("get_model_revision")["model_revision"]
            draft = run("propose_change", title="Record the synthetic inquiry deferral",
                        changes=changes, expected_revision=initial, author="synthetic-author",
                        origin="human-authored")["data"]
            pid = draft["proposal_id"]
            preview = run("preview_change", proposal_id=pid, reviewer="synthetic-reviewer")["data"]
            self.assertEqual(preview["validation_status"], "valid", preview)
            self.assertEqual(preview["validation_findings"], [])
            run("approve_change", proposal_id=pid, expected_revision=initial, identity="synthetic-reviewer")
            committed = run("commit_change", proposal_id=pid, expected_revision=initial)

            # A fresh service verifies both purposes and the retained learning.
            service = ModelService(candidate, approval=ReviewerApproval())
            self.assertEqual(run("get_model_revision")["model_revision"], committed["model_revision"])
            trace = run("get_trace", record_id="requirement-limit-reliance")["data"]["records"]["items"]
            self.assertIn("intent-book", {item["id"] for item in trace})
            trace = run("get_trace", record_id="requirement-retain-alternatives")["data"]["records"]["items"]
            self.assertIn("intent-research", {item["id"] for item in trace})
            reopened_by = run("get_dependants", record_id="requirement-discriminating-method")["data"]["items"]
            self.assertIn("decision-defer-effect", reopened_by)
            preserved = run("get_record", record_id="proposition-null-result")["data"]["record"]
            self.assertEqual(preserved["description"], report)
            unresolved = run("get_record", record_id="proposition-unresolved-effect")["data"]["record"]
            self.assertEqual(unresolved["metadata"]["epistemic"]["adoption"], "undetermined")
            self.assertEqual(unresolved["metadata"]["epistemic"]["warrants"][0]["grounds"], [])
            question = run("list_questions")["data"]["questions"]["items"][0]
            self.assertEqual((question["ID"], question["Status"]), ("OQ-001", "open"))
            run("validate_model")
            analysis = run("analyse_impact", record_id="requirement-discriminating-method", change_kind="internal")
            self.assertIn("decision-defer-effect", analysis["data"]["affected"])
            self.assertEqual(run("get_model_revision")["model_revision"], committed["model_revision"])
            self.assertEqual(verify_transition(base, candidate, ReviewerApproval()), [])
