"""Governed add-only patch on a synthetic customised trust root."""
import base64
from copy import deepcopy
import hashlib
import json
from pathlib import Path
import shutil
import tempfile
import unittest
from unittest.mock import patch

from test_foundations import write_project
from legacy_pins import archive, install_pin

from scl.approval import ReviewerApproval
from scl.domain import canonical
from scl.governance import verify_transition
from scl.service import ModelService
from scl.storage import json_bytes


class MetamodelProjectionPatchTests(unittest.TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.directory = Path(directory.name)
        self.root = self.directory / "project"
        write_project(self.root)
        self.metamodel = self.root / "knowledge/metamodel.json"
        self.nodes = self.root / "knowledge/nodes/records.json"
        self.links = self.root / "knowledge/relationships/links.json"
        graph = json.loads(self.links.read_bytes())
        for link in graph:
            link.pop("pin", None)
        self.links.write_bytes(json_bytes(graph))
        records = json.loads(self.nodes.read_bytes())
        for record in records:
            if record["id"] == "decision-compatibility-only":
                record["metadata"]["epistemic"] = {
                    "statement_type": "inference", "adoption": "undetermined",
                    "attribution": ["requirement-book-local"],
                    "warrants": [{"kind": "unresolved", "grounds": [], "rationale": "The record is only attribution."}],
                }
        self.nodes.write_bytes(json_bytes(records))
        self.service = ModelService(self.root, approval=ReviewerApproval())

    def customise(self):
        metamodel = json.loads(self.metamodel.read_bytes())
        self.projection = metamodel.pop("semantic_projection")
        metamodel["consumer_documentation"] = {"example": "Consumer-specific terminology."}
        self.metamodel.write_bytes(canonical(metamodel))
        return metamodel

    def call(self, operation, **params):
        return self.service.execute(operation, **params)

    def plan(self):
        response = self.call("plan_metamodel_migration")
        self.assertEqual(response["status"], "ok", response)
        return response["data"]["projection_patch"]

    def submit(self, change, extra=()):
        revision = self.call("get_model_revision")["model_revision"]
        reply = self.call("propose_change", title="Review projection patch", changes=[change, *extra],
                          expected_revision=revision, origin="human-authored", author="test-author")
        self.assertEqual(reply["status"], "ok", reply)
        return reply["data"], revision

    def test_projection_rebaseline_packet_is_read_only_and_binds_exact_bytes(self):
        self.customise()
        previous = self.metamodel.read_bytes()
        result = self.call("review_projection_rebaseline")
        self.assertEqual(result["status"], "ok", result)
        body = result["data"]
        self.assertFalse(body["authorised"])
        self.assertFalse(body["writes"])
        self.assertEqual(body["model_revision"], self.call("get_model_revision")["model_revision"])
        self.assertEqual(body["metamodel_base_sha256"], hashlib.sha256(previous).hexdigest())
        verified = self.call("review_projection_rebaseline", packet=body)
        self.assertEqual(verified["data"], {"matches": True, "authorised": False, "writes": False})
        corrupt = deepcopy(body)
        corrupt["references"].append({"reference": "not-reviewed"})
        self.assertNotEqual("ok", self.call("review_projection_rebaseline", packet=corrupt)["status"])
        self.assertEqual(previous, self.metamodel.read_bytes())
        self.metamodel.write_bytes(previous + b" ")
        self.assertNotEqual("ok", self.call("review_projection_rebaseline", packet=body)["status"])

    def test_signed_replay_preserves_legacy_warrant_attribution_and_existing_records(self):
        from cryptography.hazmat.primitives.asymmetric.mldsa import MLDSA65PrivateKey

        metamodel = self.customise()
        literal = b"0.123456789012345678901234567890"
        base_bytes = self.metamodel.read_bytes().replace(
            b'"example":"Consumer-specific terminology."',
            b'"example":"Consumer-specific terminology.","precision":' + literal,
        )
        self.metamodel.write_bytes(base_bytes)
        metamodel = json.loads(base_bytes)
        private = MLDSA65PrivateKey.generate()
        public = base64.b64encode(private.public_key().public_bytes_raw()).decode("ascii")
        signers = self.directory / "allowed_signers"
        signers.write_text(f"test-reviewer mldsa65 {public}\n")
        verifier = ReviewerApproval(signers)
        self.service = ModelService(self.root, approval=verifier)
        storage = self.service.storage
        before = storage.snapshot()
        plan = self.plan()
        change = plan["change"]
        self.assertFalse(plan["writes"])
        self.assertEqual(plan["findings"], [])
        self.assertEqual(storage.snapshot(), before)
        self.assertEqual(change["foundations"], ["foundation-shared"])
        path = "knowledge/metamodel.json"
        self.assertEqual(change["base_sha256"], before[path])
        base = self.directory / "base"
        shutil.copytree(self.root, base)
        proposed, revision = self.submit(change)
        self.assertEqual(proposed["validation_status"], "valid", proposed)
        pid = proposed["proposal_id"]
        preview = self.call("preview_change", proposal_id=pid, reviewer="test-reviewer")["data"]
        payload = preview["approval_payload"]
        self.assertEqual(payload["before"][path], change["base_sha256"])
        self.assertEqual(payload["after"][path], change["candidate_sha256"])
        self.assertEqual(self.call("commit_change", proposal_id=pid, expected_revision=revision)["findings"][0]["rule"],
                         "approval.required")
        signature = base64.b64encode(private.sign(canonical(payload), b"scl-iomr-v1")).decode("ascii")
        approved = self.call("approve_change", proposal_id=pid, expected_revision=revision,
                             identity="test-reviewer", signature=signature)
        self.assertEqual(approved["status"], "ok", approved)
        committed = self.call("commit_change", proposal_id=pid, expected_revision=revision)
        self.assertEqual(committed["status"], "ok", committed)
        metamodel["semantic_projection"] = self.projection
        candidate_bytes = self.metamodel.read_bytes()
        self.assertEqual(json.loads(candidate_bytes), metamodel)
        self.assertTrue(candidate_bytes.startswith(base_bytes.removesuffix(b"}\n") + b","))
        self.assertIn(literal, candidate_bytes)
        self.assertEqual(hashlib.sha256(candidate_bytes).hexdigest(), change["candidate_sha256"])
        for path in ("imk.json", "knowledge/nodes/records.json", "knowledge/relationships/links.json"):
            self.assertEqual(storage.snapshot()[path], before[path])
        self.assertTrue(self.call("get_history")["data"]["verified"])
        self.assertEqual(verify_transition(base, self.root, verifier), [])

        receipt = self.root / ".scl" / "receipts" / f"{pid}.json"
        tampered = json.loads(receipt.read_bytes())
        tampered["approval"]["signature"] = "forged"
        receipt.write_bytes(json_bytes(tampered))
        self.assertEqual(verify_transition(base, self.root, verifier)[0].rule, "approval.invalid")

    def test_refuses_changed_digest_scope_mixed_operations_and_unreviewed_edit(self):
        self.customise()
        change = self.plan()["change"]
        for fields, rule in (
            ({"base_sha256": "0" * 64}, "metamodel.patch_base"),
            ({"candidate_sha256": "0" * 64}, "metamodel.patch_candidate"),
            ({"foundations": []}, "metamodel.patch_scope"),
            ({"patch": "replace"}, "metamodel.patch"),
            ({"operations": []}, "metamodel.patch"),
        ):
            with self.subTest(fields=fields):
                proposal, _revision = self.submit({**change, **fields})
                self.assertIn(rule, [finding["rule"] for finding in proposal["validation_findings"]])
        proposal, _revision = self.submit(change, extra=[{"op": "migrate_metamodel", "target": "2.0.0"}])
        self.assertEqual(proposal["validation_findings"][0]["rule"], "metamodel.migration")
        base = self.directory / "base"
        shutil.copytree(self.root, base)
        metamodel = json.loads(self.metamodel.read_bytes())
        metamodel["semantic_projection"] = self.projection
        self.metamodel.write_bytes(json_bytes(metamodel))
        self.assertEqual(verify_transition(base, self.root, ReviewerApproval())[0].rule, "governance.unsigned")

    def test_refuses_projection_that_changes_a_verified_exact_pin_context(self):
        revision = archive(self.root)
        install_pin(self.root, "realisation-research", revision, compatibility="exact")
        before = self.call("get_record", record_id="requirement-shared-meaning", realisation="realisation-research")
        self.assertEqual(before["status"], "ok", before)
        self.customise()
        snapshot = self.service.storage.snapshot()
        plan = self.plan()
        self.assertIsNone(plan["change"])
        self.assertEqual(plan["findings"][0]["rule"], "metamodel.pin_semantics")
        self.assertEqual(plan["findings"][0]["record_id"], "realisation-research")
        self.assertEqual(self.service.storage.snapshot(), snapshot)

    def test_verified_exact_pin_with_unchanged_context_survives_the_patch(self):
        records = json.loads(self.nodes.read_bytes())
        records.append({"id": "realisation-reader", "name": "Archive reader", "type": "Realisation",
                        "description": "Read an archived foundation with no local additions.",
                        "metadata": {"basis": "stated", "context_selection": "foundation"}})
        self.nodes.write_bytes(json_bytes(records))
        archive_revision = archive(self.root)
        install_pin(self.root, "realisation-reader", archive_revision, compatibility="exact")
        self.customise()
        read = {"record_id": "requirement-shared-meaning", "realisation": "realisation-reader"}
        before = self.call("get_record", **read)
        self.assertEqual(before["status"], "ok", before)
        proposed, revision = self.submit(self.plan()["change"])
        pid = proposed["proposal_id"]
        self.assertEqual(self.call("approve_change", proposal_id=pid, expected_revision=revision,
                                   identity="test-reviewer")["status"], "ok")
        self.assertEqual(self.call("commit_change", proposal_id=pid, expected_revision=revision)["status"], "ok")
        after = self.call("get_record", **read)
        self.assertEqual(after["data"]["record"], before["data"]["record"])
        self.assertEqual(after["data"]["revision"], archive_revision)
        before_context, after_context = before["data"]["context"], after["data"]["context"]
        self.assertNotEqual(before_context.pop("time"), after_context.pop("time"))
        self.assertEqual(after_context, before_context)

        install_pin(self.root, "realisation-reader", archive_revision, compatibility="compatible")
        self.customise()
        self.assertEqual(self.plan()["findings"][0]["rule"], "metamodel.pin_semantics")

    def test_rebase_still_requires_exact_reviewed_metamodel_bytes(self):
        self.customise()
        planned_change = self.plan()["change"]
        proposal, _revision = self.submit(planned_change)
        pid = proposal["proposal_id"]
        self.metamodel.write_bytes(self.metamodel.read_bytes() + bytes([10]))
        revision = self.call("get_model_revision")["model_revision"]
        rebased = self.call("update_proposal", proposal_id=pid, changes=[planned_change],
                           expected_revision=revision, expected_proposal_revision=proposal["proposal_revision"])
        self.assertEqual(rebased["data"]["validation_findings"][0]["rule"], "metamodel.patch_base")

    def test_refuses_unclassified_fields_and_mixed_legacy_attribution(self):
        self.customise()
        candidate_change = self.plan()["change"]
        records = json.loads(self.nodes.read_bytes())
        record = next(record for record in records if record["id"] == "decision-adopted-hypothesis")
        legacy_epistemic = deepcopy(record["metadata"]["epistemic"])
        record["metadata"]["consumer_evidence"] = "Unclassified but potentially meaningful."
        record["metadata"]["epistemic"]["attribution"] = ["requirement-shared-meaning"]
        self.nodes.write_bytes(json_bytes(records))
        plan = self.plan()
        self.assertIsNone(plan["change"])
        self.assertTrue({"projection.unclassified", "epistemic.shape"}
                        <= {finding["rule"] for finding in plan["findings"]})
        proposal, _revision = self.submit(candidate_change)
        self.assertEqual(proposal["validation_status"], "invalid")
        self.assertEqual(legacy_epistemic["warrant"]["grounds"], ["requirement-shared-meaning"])

    def test_interruption_restores_the_exact_pre_patch_snapshot(self):
        self.customise()
        proposed, revision = self.submit(self.plan()["change"])
        pid = proposed["proposal_id"]
        self.assertEqual(self.call("approve_change", proposal_id=pid, expected_revision=revision,
                                   identity="test-reviewer")["status"], "ok")
        storage = self.service.storage
        before = storage.snapshot()
        original = storage._replace

        def fail_receipt(name, data):
            if name == f".scl/receipts/{pid}.json" and data is not None:
                self.assertNotEqual(storage.snapshot()["knowledge/metamodel.json"], before["knowledge/metamodel.json"])
                raise OSError("injected failure after metamodel write")
            original(name, data)

        with patch.object(storage, "_replace", side_effect=fail_receipt):
            committed = self.call("commit_change", proposal_id=pid, expected_revision=revision)
        self.assertEqual(committed["status"], "error", committed)
        self.assertEqual(storage.snapshot(), before)
        self.assertFalse((self.root / ".scl/transaction.json").exists())
