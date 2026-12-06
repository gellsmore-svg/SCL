"""Acceptance tests for the iomr-evolved 2.1.0 candidate.

Requirement ids from proposal-556331989d4edf55c5f02df0 are named on each test.
Outcomes that need human judgement are not treated as proven by these checks.
"""

from __future__ import annotations

import asyncio
import json
import shutil
import subprocess
import sys
import tempfile
import unittest
from copy import deepcopy
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from coherent_fixture import EXAMPLE, PROPOSITION, project_documents, write_project
from test_service import ROOT, requirement, seed

sys.path.insert(0, str(ROOT / "src" / "tooling"))
from scl.domain import canonical
from scl.foundations import classification_findings, pair_linkage_report
from scl.governance import verify_transition
from scl.model import structural_findings
from scl.service import OPERATIONS, ModelService
from scl.storage import JsonStorage, json_bytes

try:
    from mcp import Client
    MCP_AVAILABLE = True
except ImportError:
    MCP_AVAILABLE = False


def _service(root: Path) -> tuple[ModelService, str]:
    service = ModelService(root)
    revision = service.execute("get_model_revision")["model_revision"]
    return service, revision


class ExampleTests(unittest.TestCase):
    def test_requirement_canonical_meaning_example_is_valid(self):
        self.assertTrue(EXAMPLE.is_dir(), "run tests/coherent_fixture.py to write the example")
        self.assertFalse(any(EXAMPLE.rglob("open-questions*.md")))
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp) / "example"
            shutil.copytree(EXAMPLE, root)
            register = root / "meta" / "open-questions.md"
            register.parent.mkdir(parents=True, exist_ok=True)
            register.write_text(
                "# Open questions\n\nThis is the only independent list. Refer to a question by its ID.\n",
                encoding="utf-8",
            )
            service, _revision = _service(root)
            result = service.execute("validate_model")
            self.assertEqual(result["status"], "ok", result)
            record = service.execute("get_record", record_id="requirement-shared-meaning")["data"]["record"]
            self.assertEqual(record["id"], "requirement-shared-meaning")
            users = [
                "requirement-book-local",
                "requirement-delivery-local",
                "requirement-research-local",
                "requirement-verification-local",
            ]
            impact = service.execute("analyse_impact", record_id="requirement-shared-meaning", change_kind="contract")
            self.assertEqual(impact["data"]["affected"], users)
            self.assertNotIn("requirement-worship-local", impact["data"]["affected"])

    def test_requirement_semantic_decomposition_keeps_the_proposition(self):
        loaded = JsonStorage(EXAMPLE).load()
        linkage = loaded.by_id["linkage-irreducible"]
        self.assertEqual(linkage["description"], PROPOSITION)
        self.assertEqual(linkage["metadata"]["relations"][0]["meaning"], PROPOSITION)
        self.assertEqual(len(linkage["metadata"]["endpoints"]), 3)
        binaries = [
            node for node in loaded.nodes
            if node["type"] == "Linkage" and len(node["metadata"]["endpoints"]) == 2
        ]
        self.assertEqual([node["id"] for node in binaries], ["linkage-scripture-narrative"])
        self.assertEqual(len(binaries[0]["metadata"]["relations"]), 2)

    def test_requirement_linkage_surface_pair_check_is_opt_in(self):
        loaded = JsonStorage(EXAMPLE).load()
        self.assertEqual(pair_linkage_report(loaded), [])
        self.assertFalse(any(item.rule == "linkage.pair" for item in structural_findings(loaded)))
        copy = deepcopy(loaded)
        extra = deepcopy(copy.by_id["linkage-scripture-narrative"])
        extra["id"] = "linkage-scripture-narrative-again"
        extra["name"] = "Second pair surface"
        copy.nodes.append(extra)
        self.assertEqual(pair_linkage_report(copy)[0]["endpoints"], ["domain-narrative", "domain-scripture"])
        self.assertFalse(any(item.rule == "linkage.pair" for item in structural_findings(copy)))

    def test_requirement_validation_scopes_separate_linkage_failure(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            write_project(root)
            nodes = json.loads((root / "knowledge/nodes/records.json").read_text())
            for node in nodes:
                if node["id"] == "linkage-scripture-narrative":
                    node["metadata"]["endpoints"] = ["domain-scripture", "domain-missing"]
            (root / "knowledge/nodes/records.json").write_bytes(json_bytes(nodes))
            service, _revision = _service(root)
            scopes = service.execute("validate_scopes")
            self.assertEqual(scopes["status"], "ok", scopes)
            data = scopes["data"]
            self.assertEqual(data["domains"]["domain-scripture"]["status"], "valid")
            self.assertEqual(data["domains"]["domain-narrative"]["status"], "valid")
            self.assertEqual(data["domains"]["domain-worship"]["status"], "valid")
            self.assertEqual(data["linkages"]["linkage-scripture-narrative"]["status"], "invalid")
            self.assertEqual(data["model"]["status"], "invalid")
            scripture = service.execute("validate_model", scope="domain:domain-scripture")
            self.assertEqual(scripture["status"], "ok", scripture)
            broken = service.execute("validate_model", scope="linkage:linkage-scripture-narrative")
            self.assertEqual(broken["findings"][0]["rule"], "linkage.endpoint")

    def test_requirement_semantic_impact_distinguishes_internal_contract_and_revision(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp) / "example"
            shutil.copytree(EXAMPLE, root, ignore=shutil.ignore_patterns(".scl"))
            service, _revision = _service(root)
            internal = service.execute("analyse_impact", record_id="requirement-research-local", change_kind="internal")["data"]
            self.assertEqual(internal["affected"], [])
            self.assertIn("domain-worship", internal["unaffected_domains"])
            self.assertIn("domain-narrative", internal["unaffected_domains"])
            self.assertNotIn("domain-scripture", internal["unaffected_domains"])
            self.assertFalse(internal["pins_rewritten"])
            revision = service.execute("analyse_impact", record_id="foundation-shared", change_kind="revision")["data"]
            self.assertEqual(revision["affected"], ["realisation-delivery", "realisation-research", "realisation-verification"])
            self.assertNotIn("realisation-book", revision["affected"])


class ServiceBoundaryTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name) / "project"
        write_project(self.root)
        self.keys = tempfile.TemporaryDirectory()
        key = Path(self.keys.name) / "review"
        subprocess.run(["ssh-keygen", "-q", "-t", "ed25519", "-N", "", "-f", str(key)], check=True)
        self.signers = Path(self.keys.name) / "allowed_signers"
        self.signers.write_text("test-reviewer " + key.with_suffix(".pub").read_text())
        self.key = key
        from scl.approval import SSHApproval
        self.service = ModelService(self.root, approval=SSHApproval(self.signers))
        self.revision = self.service.execute("get_model_revision")["model_revision"]

    def tearDown(self):
        self.tmp.cleanup()
        self.keys.cleanup()

    def sign(self, payload):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "payload"
            path.write_bytes(canonical(payload))
            subprocess.run(["ssh-keygen", "-Y", "sign", "-f", str(self.key), "-n", "scl-iomr-v1", str(path)], check=True, capture_output=True)
            return path.with_suffix(".sig").read_text()

    def commit(self, proposal_id):
        preview = self.service.execute("preview_change", proposal_id=proposal_id, reviewer="test-reviewer")
        self.assertEqual(preview["data"]["validation_status"], "valid", preview)
        signature = self.sign(preview["data"]["approval_payload"])
        approved = self.service.execute(
            "approve_change", proposal_id=proposal_id, identity="test-reviewer",
            signature=signature, expected_revision=self.revision,
        )
        self.assertEqual(approved["status"], "ok", approved)
        committed = self.service.execute("commit_change", proposal_id=proposal_id, expected_revision=self.revision)
        self.assertEqual(committed["status"], "ok", committed)
        return committed

    def test_requirement_canonical_meaning_rejects_a_second_id(self):
        copied = deepcopy(self.service.execute("get_record", record_id="requirement-shared-meaning")["data"]["record"])
        copied["id"] = "requirement-shared-meaning"
        result = self.service.execute(
            "propose_change", title="Copy shared meaning",
            changes=[{"op": "add_record", "record": copied}], expected_revision=self.revision,
        )
        self.assertEqual(result["data"]["validation_status"], "invalid")
        self.assertEqual(result["data"]["validation_findings"][0]["rule"], "record.id-prefix")

    def test_requirement_realisation_isolation_and_pins(self):
        before = self.service.execute("get_record", record_id="requirement-shared-meaning")["data"]["record"]["description"]
        silent = self.service.execute(
            "propose_change", title="Silent foundation edit",
            changes=[{"op": "update_record", "id": "requirement-shared-meaning", "patch": {"description": "Rewritten without review."}}],
            expected_revision=self.revision, origin="human-authored", author="test",
        )
        self.assertEqual(silent["data"]["validation_status"], "invalid")
        self.assertEqual(silent["data"]["validation_findings"][0]["rule"], "foundation.implicit")
        flagged = self.service.execute(
            "propose_change", title="Explicit foundation edit",
            changes=[{
                "op": "update_record", "id": "requirement-shared-meaning",
                "foundation_change": True,
                "patch": {"description": "Reviewed foundation wording."},
            }],
            expected_revision=self.revision, origin="human-authored", author="test",
        )
        self.assertEqual(flagged["data"]["validation_status"], "valid", flagged)
        unsigned = self.service.execute("commit_change", proposal_id=flagged["data"]["proposal_id"], expected_revision=self.revision)
        self.assertEqual(unsigned["findings"][0]["rule"], "approval.required")
        self.assertEqual(self.service.execute("get_record", record_id="requirement-shared-meaning")["data"]["record"]["description"], before)
        local = self.service.execute(
            "propose_change", title="Local research note",
            changes=[{"op": "update_record", "id": "requirement-research-local", "patch": {"description": "Research note revised locally."}}],
            expected_revision=self.revision, origin="human-authored", author="test",
        )
        self.commit(local["data"]["proposal_id"])
        self.assertEqual(self.service.execute("get_record", record_id="requirement-shared-meaning")["data"]["record"]["description"], before)
        pins = {
            item["from"]: item["pin"]["revision"]
            for item in json.loads((self.root / "knowledge/relationships/links.json").read_text())
            if item["type"] == "references"
        }
        self.assertEqual(pins["realisation-verification"], "rev-contract-0")
        self.assertEqual(pins["realisation-delivery"], "rev-contract-1")
        moved = self.service.execute(
            "propose_change", title="Move delivery pin only",
            changes=[
                {"op": "remove_relationship", "id": "realisation-delivery-references-foundation-shared", "reason": "Replace the delivery pin with a new revision."},
                {"op": "add_relationship", "relationship": {
                    "type": "references", "from": "realisation-delivery", "to": "foundation-shared",
                    "rationale": "Delivery now pins a later foundation revision.",
                    "pin": {"revision": "rev-contract-2", "compatibility": "exact"},
                }},
            ],
            expected_revision=self.service.execute("get_model_revision")["model_revision"],
            origin="human-authored", author="test",
        )
        self.revision = self.service.execute("get_model_revision")["model_revision"]
        self.commit(moved["data"]["proposal_id"])
        pins = {
            item["from"]: item["pin"]["revision"]
            for item in json.loads((self.root / "knowledge/relationships/links.json").read_text())
            if item["type"] == "references"
        }
        self.assertEqual(pins["realisation-delivery"], "rev-contract-2")
        self.assertEqual(pins["realisation-verification"], "rev-contract-0")
        self.assertEqual(self.service.execute("get_record", record_id="requirement-shared-meaning")["data"]["record"]["description"], before)

    def test_requirement_label_validation_is_outside_model_authority(self):
        before = self.service.execute("get_model_revision")["model_revision"]
        original = (self.root / "knowledge/nodes/records.json").read_bytes()
        current = self.service.execute("get_classification")["data"]
        self.assertEqual(current["document"]["groups"][1]["id"], "research.priority")
        document = deepcopy(current["document"])
        document["groups"].append({
            "id": "editorial.audience",
            "namespace": "editorial",
            "name": "audience",
            "labels": ["reader"],
            "min": 0,
            "max": 1,
        })
        duplicate = self.service.execute(
            "put_classification", document=document, expected_classification_revision=current["revision"],
        )
        self.assertEqual(duplicate["findings"][0]["rule"], "classification.identity")
        self.assertEqual((self.root / "classification.json").read_bytes(), (EXAMPLE / "classification.json").read_bytes())
        empty = {"groups": [{
            "id": "empty.scope", "namespace": "empty", "name": "scope",
            "entity_types": [], "labels": ["x"], "min": 0, "max": 1,
        }], "assignments": [{"group": "empty.scope", "record": "requirement-book-local", "labels": ["x"]}]}
        findings = {item.rule for item in classification_findings(empty, JsonStorage(self.root).load())}
        self.assertIn("classification.scope", findings)
        unknown = deepcopy(current["document"])
        unknown["assignments"][0]["labels"] = ["unknown"]
        findings = {item.rule for item in classification_findings(unknown, JsonStorage(self.root).load())}
        self.assertIn("classification.vocabulary", findings)
        many = deepcopy(current["document"])
        many["assignments"][0]["labels"] = ["reader", "scholar", "extra"]
        self.assertTrue(any(item.rule == "classification.cardinality" or item.rule == "classification.vocabulary" for item in classification_findings(many, JsonStorage(self.root).load())))
        none = deepcopy(current["document"])
        none["groups"][0]["min"] = 0
        none["groups"][0]["max"] = 0
        none["groups"][0]["labels"] = []
        none["assignments"] = [item for item in none["assignments"] if item["group"] != "editorial.audience"]
        none["assignments"].append({"group": "editorial.audience", "record": "requirement-book-local", "labels": []})
        self.assertEqual(classification_findings(none, JsonStorage(self.root).load()), [])
        stored = self.service.execute(
            "put_classification", document=current["document"], expected_classification_revision=current["revision"],
        )
        self.assertEqual(stored["status"], "ok", stored)
        self.assertEqual(self.service.execute("get_model_revision")["model_revision"], before)
        self.assertEqual((self.root / "knowledge/nodes/records.json").read_bytes(), original)
        self.assertNotIn(b"scholar", original)
        clash = self.service.execute(
            "put_classification", document=current["document"], expected_classification_revision="stale",
        )
        self.assertEqual(clash["findings"][0]["rule"], "classification.conflict")

    def test_classification_path_cannot_escape_or_replace_the_model(self):
        config = json.loads((self.root / "imk.json").read_text())
        config["classification"] = "../outside.json"
        (self.root / "imk.json").write_bytes(json_bytes(config))
        escaped = ModelService(self.root).execute("get_classification")
        self.assertEqual(escaped["findings"][0]["rule"], "storage.path")
        self.assertFalse((self.root.parent / "outside.json").exists())
        config["classification"] = "knowledge/nodes/records.json"
        (self.root / "imk.json").write_bytes(json_bytes(config))
        hidden = ModelService(self.root).execute("put_classification", document={"groups": [], "assignments": []}, expected_classification_revision="x")
        self.assertEqual(hidden["findings"][0]["rule"], "storage.path")

    def test_requirement_epistemic_axes_do_not_grant_approval(self):
        hypothesis = self.service.execute("get_record", record_id="decision-adopted-hypothesis")["data"]["record"]
        self.assertEqual(hypothesis["metadata"]["epistemic"]["statement_type"], "hypothesis")
        self.assertEqual(hypothesis["metadata"]["epistemic"]["adoption"], "adopted")
        self.assertEqual(hypothesis["status"], "planned")
        self.assertEqual(hypothesis["metadata"]["basis"], "stated")
        compatibility = self.service.execute("get_record", record_id="decision-compatibility-only")["data"]["record"]
        self.assertEqual(compatibility["metadata"]["epistemic"]["warrant"]["kind"], "compatibility")
        self.assertEqual(compatibility["metadata"]["epistemic"]["adoption"], "undetermined")
        self.assertEqual(compatibility["metadata"]["epistemic"]["warrant"]["grounds"], [])
        plain = self.service.execute("get_record", record_id="requirement-worship-local")["data"]["record"]
        self.assertNotIn("epistemic", plain["metadata"])
        bad = deepcopy(hypothesis)
        bad["metadata"]["epistemic"]["statement_type"] = "truth"
        loaded = JsonStorage(self.root).load()
        loaded.nodes = [bad if node["id"] == bad["id"] else node for node in loaded.nodes]
        self.assertTrue(any(item.rule == "epistemic.vocabulary" for item in structural_findings(loaded)))

    def test_requirement_domain_ownership_surfaces_cross_context_names(self):
        record = {
            "id": "requirement-research-copy",
            "type": "Requirement",
            "name": "Shared canonical meaning",
            "description": "A second record with the foundation name.",
            "metadata": {
                "basis": "stated",
                "acceptance": "Given a copy, validation surfaces it for review.",
                "authority": {"context": "realisation-research", "kind": "realisation"},
            },
        }
        result = self.service.execute(
            "propose_change", title="Semantic duplicate",
            changes=[
                {"op": "add_record", "record": record},
                {"op": "add_relationship", "relationship": {
                    "type": "specifies", "from": "requirement-research-copy", "to": "model-research",
                    "rationale": "The copy is attached so the candidate can be validated.",
                }},
            ],
            expected_revision=self.revision, origin="human-authored", author="test",
        )
        self.assertTrue(any(item["rule"] == "identity.duplicate" for item in result["data"]["validation_findings"]))
        record["metadata"]["distinct_meaning"] = True
        record["metadata"]["distinct_reason"] = "This note is a different research claim, not the shared meaning."
        acknowledged = self.service.execute(
            "propose_change", title="Acknowledged distinct name",
            changes=[
                {"op": "add_record", "record": record},
                {"op": "add_relationship", "relationship": {
                    "type": "specifies", "from": "requirement-research-copy", "to": "model-research",
                    "rationale": "The copy is attached so the candidate can be validated.",
                }},
            ],
            expected_revision=self.revision, origin="human-authored", author="test",
        )
        self.assertEqual(acknowledged["data"]["validation_status"], "valid", acknowledged)

    def test_signed_foundation_record_still_detects_tampering(self):
        base = Path(self.tmp.name) / "base"
        shutil.copytree(self.root, base)
        local = self.service.execute(
            "propose_change", title="Local book note",
            changes=[{"op": "update_record", "id": "requirement-book-local", "patch": {"description": "Book note revised locally."}}],
            expected_revision=self.revision, origin="human-authored", author="test",
        )
        self.commit(local["data"]["proposal_id"])
        self.assertEqual(verify_transition(base, self.root, self.service.approval), [])
        path = self.root / "knowledge/nodes/records.json"
        nodes = json.loads(path.read_text())
        for node in nodes:
            if node["id"] == "requirement-shared-meaning":
                node["description"] = "Forged foundation text"
        path.write_bytes(json_bytes(nodes))
        self.assertEqual(verify_transition(base, self.root, self.service.approval)[0].rule, "governance.unsigned")

    def test_migration_plan_does_not_write(self):
        before = (self.root / "imk.json").read_bytes()
        meta = (self.root / "knowledge/metamodel.json").read_bytes()
        plan = self.service.execute("plan_metamodel_migration", target="2.0.0")["data"]
        self.assertTrue(plan["dry_run"])
        self.assertFalse(plan["writes"])
        self.assertIn("foundation-shared", plan["blocking_records"])
        self.assertNotIn("requirement-shared-meaning", plan["blocking_records"])
        self.assertTrue(plan["rollback_blocked"])
        self.assertEqual((self.root / "imk.json").read_bytes(), before)
        self.assertEqual((self.root / "knowledge/metamodel.json").read_bytes(), meta)

    def test_cli_matches_service_for_new_operations(self):
        params = {"record_id": "foundation-shared", "change_kind": "revision"}
        completed = subprocess.run(
            [sys.executable, str(ROOT / "imk"), "--root", str(self.root), "api", "analyse_impact", "--json", json.dumps(params)],
            capture_output=True, text=True,
        )
        self.assertEqual(completed.returncode, 0, completed.stderr)
        self.assertEqual(json.loads(completed.stdout), self.service.execute("analyse_impact", **params))
        scopes = subprocess.run(
            [sys.executable, str(ROOT / "imk"), "--root", str(self.root), "api", "validate_scopes", "--json", "{}"],
            capture_output=True, text=True,
        )
        self.assertEqual(scopes.returncode, 0, scopes.stderr)
        self.assertEqual(json.loads(scopes.stdout)["data"]["model"]["status"], "valid")

    @unittest.skipUnless(MCP_AVAILABLE, "install .[mcp] to run MCP contract tests")
    def test_mcp_keeps_nested_21_fields(self):
        from scl.mcp_server import create_server

        async def run():
            server = create_server(self.root)
            async with Client(server) as client:
                impact_params = {"record_id": "foundation-shared", "change_kind": "revision"}
                impact = await client.call_tool("scl_analyse_impact", impact_params)
                self.assertEqual(impact.structured_content, self.service.execute("analyse_impact", **impact_params))
                scopes = await client.call_tool("scl_validate_scopes", {})
                self.assertEqual(scopes.structured_content["data"]["model"]["status"], "valid")
                schema = await client.call_tool("scl_get_api_schema", {"operation": "propose_change"})
                encoded = json.dumps(schema.structured_content)
                self.assertIn("foundation_change", encoded)
                self.assertIn("authority", encoded)
                self.assertIn("epistemic", encoded)
                self.assertIn('"pin"', encoded)
                proposal = {
                    "title": "MCP nested epistemic record",
                    "changes": [
                        {"op": "add_record", "record": {
                            "id": "decision-mcp-hypothesis",
                            "type": "Decision",
                            "name": "MCP hypothesis",
                            "description": "Nested epistemic fields survive the MCP adapter.",
                            "status": "planned",
                            "metadata": {
                                "basis": "stated",
                                "authority": {"context": "realisation-research", "kind": "realisation"},
                                "epistemic": {
                                    "statement_type": "hypothesis",
                                    "warrant": {"kind": "coherence", "grounds": ["requirement-shared-meaning"]},
                                    "adoption": "provisional",
                                },
                            },
                        }},
                        {"op": "add_relationship", "relationship": {
                            "type": "constrains",
                            "from": "decision-mcp-hypothesis",
                            "to": "model-research",
                            "rationale": "The MCP adapter must keep the epistemic object intact.",
                        }},
                    ],
                    "expected_revision": self.revision,
                    "origin": "human-authored",
                    "author": "test",
                }
                via_mcp = await client.call_tool("scl_propose_change", proposal)
                via_service = self.service.execute("propose_change", **proposal)
                self.assertEqual(via_mcp.structured_content, via_service)
                stored = via_mcp.structured_content["data"]["changes"][0]["record"]["metadata"]
                self.assertEqual(stored["authority"]["context"], "realisation-research")
                self.assertEqual(stored["epistemic"]["statement_type"], "hypothesis")
                self.assertEqual(stored["epistemic"]["adoption"], "provisional")

        asyncio.run(run())


class CompatibilityTests(unittest.TestCase):
    def test_requirement_realisation_isolation_keeps_2_0_0_closed(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = seed(Path(tmp) / "project")
            (root / "meta").mkdir()
            (root / "meta" / "open-questions.md").write_text(
                "# Open questions\n\nThis is the only independent list. Refer to a question by its ID.\n",
                encoding="utf-8",
            )
            service = ModelService(root)
            revision = service.execute("get_model_revision")["model_revision"]
            self.assertEqual(service.execute("validate_model")["status"], "ok")
            self.assertNotIn("experimental", service.execute("get_metamodel")["data"])
            result = service.execute(
                "propose_change", title="Foundation on 2.0.0",
                changes=[{"op": "add_record", "record": {
                    "id": "foundation-shared", "type": "Foundation", "name": "Shared",
                    "description": "Not valid on 2.0.0.", "metadata": {"basis": "stated"},
                }}],
                expected_revision=revision, origin="human-authored", author="test",
            )
            self.assertTrue(any("2.0.0" in item["message"] for item in result["data"]["validation_findings"]))
            stale = service.execute("add_requirement", record=requirement("Another"), parent_id="model-a", expected_revision="stale")
            self.assertEqual(stale["findings"][0]["rule"], "revision.conflict")

    def test_operations_are_advertised_once(self):
        self.assertIn("analyse_impact", OPERATIONS)
        self.assertIn("put_classification", OPERATIONS)
        self.assertEqual(len(OPERATIONS), len(set(OPERATIONS)))


class ExampleSyncTests(unittest.TestCase):
    def test_committed_example_matches_the_fixture(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            write_project(root)
            for relative in project_documents():
                self.assertEqual((root / relative).read_bytes(), (EXAMPLE / relative).read_bytes(), relative)


if __name__ == "__main__":
    unittest.main()
