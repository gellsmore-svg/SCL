"""Acceptance tests for the iomr-evolved 2.1.0 candidate.

Requirement ids from proposal-556331989d4edf55c5f02df0 are named on each test.
Outcomes that need human judgement are not treated as proven by these checks.
"""

from __future__ import annotations

import asyncio
import hashlib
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
from legacy_pins import archive, install_pin, legacy_archives

sys.path.insert(0, str(ROOT / "src" / "tooling"))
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
            # Iteration 4 (#48/#50): a claim citing it as warrant grounds and the
            # linkages over its affected users are semantic dependants too.
            self.assertEqual(impact["data"]["affected"], sorted(users + [
                "decision-adopted-hypothesis", "linkage-irreducible", "linkage-scripture-narrative",
            ]))
            self.assertNotIn("requirement-worship-local", impact["data"]["affected"])
            self.assertEqual(impact["data"]["invalid"], [])
            self.assertNotIn("domain-narrative", impact["data"]["unaffected_domains"])
            self.assertNotIn("domain-scripture", impact["data"]["unaffected_domains"])
            self.assertIn("domain-worship", impact["data"]["unaffected_domains"])
            self.assertIn("domain-narrative", impact["data"]["affected_domains"])
            self.assertIn("domain-scripture", impact["data"]["affected_domains"])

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

    def test_requirement_linkage_pair_identity_is_the_default(self):
        # Iteration 4 (#50): one linkage per endpoint set in a context is the default, not opt-in.
        loaded = JsonStorage(EXAMPLE).load()
        self.assertEqual(pair_linkage_report(loaded), [])
        self.assertFalse(any(item.rule == "linkage.pair" for item in structural_findings(loaded)))
        copy = deepcopy(loaded)
        extra = deepcopy(copy.by_id["linkage-scripture-narrative"])
        extra["id"] = "linkage-scripture-narrative-again"
        extra["name"] = "Second pair surface"
        copy.nodes.append(extra)
        self.assertEqual(pair_linkage_report(copy)[0]["endpoints"], ["requirement-book-local", "requirement-research-local"])
        flagged = {item.record_id for item in structural_findings(copy) if item.rule == "linkage.pair"}
        self.assertEqual(flagged, {"linkage-scripture-narrative", "linkage-scripture-narrative-again"})
        # A reviewed exception is explicit, per linkage.
        extra["metadata"]["distinct_meaning"] = True
        extra["metadata"]["distinct_reason"] = "A separately reviewed reading with its own warrant."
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
            # The linkages that have it as an endpoint depend on its meaning.
            self.assertEqual(internal["affected"], ["linkage-irreducible", "linkage-scripture-narrative"])
            self.assertIn("domain-worship", internal["unaffected_domains"])
            self.assertIn("domain-narrative", internal["unaffected_domains"])
            self.assertNotIn("domain-scripture", internal["unaffected_domains"])
            self.assertFalse(internal["pins_rewritten"])
            revision = service.execute("analyse_impact", record_id="foundation-shared", change_kind="revision")["data"]
            self.assertEqual(revision["affected"], ["realisation-delivery", "realisation-research", "realisation-verification"])
            self.assertNotIn("realisation-book", revision["affected"])
            self.assertIn("realisation-book", revision["unknown"])
            self.assertFalse(revision["pins_rewritten"])
            self.assertTrue(any("compatible" in item.casefold() for item in revision["uncertainty"]))


class ServiceBoundaryTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name) / "project"
        write_project(self.root)
        self.service = ModelService(self.root)
        self.revision = self.service.execute("get_model_revision")["model_revision"]

    def tearDown(self):
        self.tmp.cleanup()

    def commit(self, proposal_id):
        preview = self.service.execute("preview_change", proposal_id=proposal_id, reviewer="test-reviewer")
        self.assertEqual(preview["data"]["validation_status"], "valid", preview)
        approved = self.service.execute(
            "approve_change", proposal_id=proposal_id, identity="test-reviewer",
            expected_revision=self.revision,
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
        # Pins are legacy data (#69): a new pin is refused at authoring, and existing pins are untouched.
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
        self.assertEqual(moved["data"]["validation_status"], "invalid", moved)
        self.assertEqual(moved["data"]["validation_findings"][0]["rule"], "realisation.pin", moved)
        pins = {
            item["from"]: item["pin"]["revision"]
            for item in json.loads((self.root / "knowledge/relationships/links.json").read_text())
            if item["type"] == "references"
        }
        self.assertEqual(pins["realisation-delivery"], "rev-contract-1")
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

    def test_reviewed_foundation_record_still_detects_tampering(self):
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
        classification = subprocess.run(
            [sys.executable, str(ROOT / "imk"), "--root", str(self.root), "api", "validate_classification", "--json", "{}"],
            capture_output=True, text=True,
        )
        self.assertEqual(classification.returncode, 0, classification.stderr)
        self.assertEqual(json.loads(classification.stdout), self.service.execute("validate_classification"))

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
                classification = await client.call_tool("scl_validate_classification", {})
                self.assertEqual(classification.structured_content, self.service.execute("validate_classification"))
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


class DefectTests(unittest.TestCase):
    """Issues 31-33. These checks name the acceptance the earlier tests missed."""

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name) / "project"
        write_project(self.root)
        self.service = ModelService(self.root)
        self.revision = self.service.execute("get_model_revision")["model_revision"]

    def tearDown(self):
        self.tmp.cleanup()

    def _commit(self, proposal_id):
        approved = self.service.execute(
            "approve_change", proposal_id=proposal_id, identity="test-reviewer",
            expected_revision=self.revision,
        )
        self.assertEqual(approved["status"], "ok", approved)
        committed = self.service.execute("commit_change", proposal_id=proposal_id, expected_revision=self.revision)
        self.assertEqual(committed["status"], "ok", committed)
        self.revision = committed["model_revision"]
        return committed

    def _links(self):
        path = self.root / "knowledge/relationships/links.json"
        return path, json.loads(path.read_text(encoding="utf-8"))

    def _write_links(self, path, links):
        path.write_bytes(json_bytes(links))

    def test_missing_required_assignment_and_invalid_labels(self):
        loaded = JsonStorage(self.root).load()
        current = self.service.execute("get_classification")["data"]["document"]
        self.assertEqual(classification_findings(current, loaded), [])
        required = deepcopy(current)
        required["groups"][0]["min"] = 1
        required["assignments"] = [item for item in required["assignments"] if item["group"] != "editorial.audience"]
        missing = classification_findings(required, loaded)
        missing_ids = {item.record_id for item in missing if item.message.startswith("Required assignment for editorial.audience")}
        self.assertIn("requirement-worship-local", missing_ids)
        self.assertIn("requirement-book-local", missing_ids)
        self.assertNotIn("domain-scripture", missing_ids)
        optional = deepcopy(current)
        optional["assignments"] = [item for item in optional["assignments"] if item["record"] != "requirement-worship-local"]
        self.assertEqual(classification_findings(optional, loaded), [])
        narrow = deepcopy(current)
        narrow["groups"] = [group for group in narrow["groups"] if group["id"] == "research.priority"]
        narrow["assignments"] = [item for item in narrow["assignments"] if item["group"] == "research.priority"]
        self.assertEqual(classification_findings(narrow, loaded), [])
        omitted = deepcopy(narrow)
        omitted["assignments"] = []
        omitted_findings = classification_findings(omitted, loaded)
        self.assertEqual(
            [item.record_id for item in omitted_findings if "research.priority" in item.message],
            ["requirement-research-local"],
        )
        impossible = deepcopy(current)
        impossible["groups"][0]["min"] = 3
        impossible["groups"][0]["max"] = 3
        self.assertTrue(any(item.message == "min exceeds the number of distinct labels." for item in classification_findings(impossible, loaded)))
        malformed = {
            "groups": [{
                "id": "editorial.audience",
                "namespace": "editorial",
                "name": "audience",
                "labels": [{"reader": True}, "reader"],
                "min": 1,
                "max": 1,
            }],
            "assignments": [{"group": "editorial.audience", "record": "requirement-book-local", "labels": [{"reader": True}]}],
        }
        self.assertTrue(classification_findings(malformed, loaded))
        duplicate = deepcopy(current)
        duplicate["assignments"].append(deepcopy(duplicate["assignments"][0]))
        self.assertTrue(any(item.rule == "classification.assignment" for item in classification_findings(duplicate, loaded)))
        selected = deepcopy(current)
        selected["groups"][0]["max"] = 2
        selected["assignments"][1]["labels"] = ["reader", "scholar"]
        self.assertEqual(classification_findings(selected, loaded), [])
        stored = self.service.execute("validate_classification")
        self.assertEqual(stored["data"]["validation_status"], "valid", stored)
        self.assertEqual(stored["data"]["model_revision"], self.revision)
        self.assertEqual(stored["status"], "ok")
        record = {
            "id": "requirement-research-extra",
            "type": "Requirement",
            "name": "Extra research note",
            "description": "A second research requirement in the scripture domain.",
            "status": "planned",
            "metadata": {
                "basis": "stated",
                "acceptance": "Given the research scope, a missing label assignment is a classification finding.",
                "authority": {"context": "realisation-research", "kind": "realisation"},
            },
        }
        proposed = self.service.execute(
            "propose_change", title="Add an unlabelled research requirement",
            changes=[
                {"op": "add_record", "record": record},
                {"op": "add_relationship", "relationship": {
                    "type": "specifies", "from": "requirement-research-extra", "to": "model-research",
                    "rationale": "The extra note specifies the research interaction.",
                }},
                {"op": "add_relationship", "relationship": {
                    "type": "owned_by", "from": "requirement-research-extra", "to": "domain-scripture",
                    "rationale": "The extra note belongs to the scripture domain.",
                }},
            ],
            expected_revision=self.revision, origin="human-authored", author="test",
        )
        self.assertEqual(proposed["data"]["validation_status"], "valid", proposed)
        preview = self.service.execute("preview_change", proposal_id=proposed["data"]["proposal_id"], reviewer="test-reviewer")
        self.assertEqual(preview["data"]["validation_status"], "valid", preview)
        self._commit(proposed["data"]["proposal_id"])
        model = self.service.execute("validate_model")
        self.assertEqual(model["status"], "ok", model)
        again = self.service.execute("validate_classification")
        self.assertEqual(again["data"]["validation_status"], "invalid")
        self.assertEqual(again["data"]["model_revision"], self.service.execute("get_model_revision")["model_revision"])
        self.assertTrue(any(item["record_id"] == "requirement-research-extra" for item in again["data"]["findings"]))
        self.assertNotIn(b"scholar", (self.root / "knowledge/nodes/records.json").read_bytes())
        self.assertEqual((self.root / "classification.json").read_bytes(), (EXAMPLE / "classification.json").read_bytes())

    def test_impact_distinguishes_affected_invalid_and_unknown(self):
        path, links = self._links()
        links.append({
            "id": "requirement-worship-local-depends_on-requirement-research-local",
            "type": "depends_on",
            "from": "requirement-worship-local",
            "to": "requirement-research-local",
            "rationale": "Worship reads the research note, so an internal edit still has a dependant.",
        })
        links.append({
            "id": "requirement-research-local-depends_on-requirement-worship-local",
            "type": "depends_on",
            "from": "requirement-research-local",
            "to": "requirement-worship-local",
            "rationale": "The two notes cite each other, which closes a dependency cycle.",
        })
        links.append({
            "id": "requirement-research-local-depends_on-requirement-missing",
            "type": "depends_on",
            "from": "requirement-research-local",
            "to": "requirement-missing",
            "rationale": "This edge names a record that is not in the model.",
        })
        self._write_links(path, links)
        contract = self.service.execute("analyse_impact", record_id="requirement-shared-meaning", change_kind="contract")["data"]
        self.assertIn("requirement-worship-local", contract["affected"])
        self.assertIn("requirement-book-local", contract["affected"])
        self.assertNotIn("domain-worship", contract["unaffected_domains"])
        self.assertNotIn("domain-narrative", contract["unaffected_domains"])
        internal = self.service.execute("analyse_impact", record_id="requirement-research-local", change_kind="internal")["data"]
        self.assertIn("requirement-worship-local", internal["affected"])
        self.assertNotIn("domain-worship", internal["unaffected_domains"])
        self.assertIn("domain-scripture", internal["affected_domains"])
        self.assertIn("requirement-missing", internal["invalid"])
        self.assertTrue(any("cycle" in item.casefold() for item in internal["uncertainty"]))
        nodes = json.loads((self.root / "knowledge/nodes/records.json").read_text(encoding="utf-8"))
        nodes.append(deepcopy(nodes[0]))
        (self.root / "knowledge/nodes/records.json").write_bytes(json_bytes(nodes))
        global_impact = self.service.execute("analyse_impact", record_id="requirement-research-local", change_kind="contract")["data"]
        self.assertEqual(global_impact["unaffected_domains"], [])
        self.assertTrue(global_impact["uncertainty"])
        self.assertTrue(global_impact["unknown_domains"] or global_impact["affected_domains"])

    def test_relationship_findings_stay_in_their_domain(self):
        path, links = self._links()
        for link in links:
            if link["id"] == "requirement-research-local-depends_on-requirement-shared-meaning":
                link["rationale"] = "too short"
        links.append({
            "id": "linkage-scripture-narrative-depends_on-domain-scripture",
            "type": "depends_on",
            "from": "linkage-scripture-narrative",
            "to": "domain-missing",
            "rationale": "too short",
        })
        self._write_links(path, links)
        scopes = self.service.execute("validate_scopes")["data"]
        scripture = {item["rule"] for item in scopes["domains"]["domain-scripture"]["findings"]}
        self.assertIn("rel.rationale", scripture)
        self.assertEqual(scopes["domains"]["domain-worship"]["status"], "valid")
        self.assertEqual(scopes["domains"]["domain-narrative"]["status"], "valid")
        linkage_rules = {item["rule"] for item in scopes["linkages"]["linkage-scripture-narrative"]["findings"]}
        self.assertIn("rel.rationale", linkage_rules)
        self.assertEqual(scopes["model"]["status"], "invalid")
        broken = self.service.execute("validate_model", scope="domain:domain-scripture")
        self.assertEqual(broken["findings"][0]["rule"], "rel.rationale")
        nodes = json.loads((self.root / "knowledge/nodes/records.json").read_text(encoding="utf-8"))
        nodes.append(deepcopy(nodes[0]))
        (self.root / "knowledge/nodes/records.json").write_bytes(json_bytes(nodes))
        scopes = self.service.execute("validate_scopes")["data"]
        self.assertEqual(scopes["global"]["status"], "invalid")
        self.assertEqual(scopes["model"]["status"], "invalid")

    def test_foundation_authority_transition_requires_the_flag(self):
        into = self.service.execute(
            "propose_change", title="Move a book note into the foundation",
            changes=[{"op": "update_record", "id": "requirement-book-local", "patch": {
                "metadata": {"authority": {"context": "foundation-shared", "kind": "foundation"}},
            }}],
            expected_revision=self.revision, origin="human-authored", author="test",
        )
        self.assertEqual(into["data"]["validation_findings"][0]["rule"], "foundation.implicit")
        flagged = self.service.execute(
            "propose_change", title="Review the move into the foundation",
            changes=[{"op": "update_record", "id": "requirement-book-local", "foundation_change": True, "patch": {
                "metadata": {"authority": {"context": "foundation-shared", "kind": "foundation"}},
            }}],
            expected_revision=self.revision, origin="human-authored", author="test",
        )
        self.assertEqual(flagged["data"]["validation_status"], "valid", flagged)
        out = self.service.execute(
            "propose_change", title="Move shared meaning out of the foundation",
            changes=[{"op": "update_record", "id": "requirement-shared-meaning", "patch": {
                "metadata": {"authority": {"context": "realisation-book", "kind": "realisation"}},
            }}],
            expected_revision=self.revision, origin="human-authored", author="test",
        )
        self.assertEqual(out["data"]["validation_findings"][0]["rule"], "foundation.implicit")
        incoming = self.service.execute(
            "propose_change", title="Deliver worship into the shared intent",
            changes=[{"op": "add_relationship", "relationship": {
                "type": "delivers", "from": "outcome-worship", "to": "intent-shared",
                "rationale": "Worship would deliver the shared intent and change its meaning.",
            }}],
            expected_revision=self.revision, origin="human-authored", author="test",
        )
        self.assertEqual(incoming["data"]["validation_findings"][0]["rule"], "foundation.implicit")
        ordinary = self.service.execute(
            "propose_change", title="Worship depends on the shared meaning",
            changes=[{"op": "add_relationship", "relationship": {
                "type": "depends_on", "from": "requirement-worship-local", "to": "requirement-shared-meaning",
                "rationale": "Worship cites the shared meaning without rewriting it.",
            }}],
            expected_revision=self.revision, origin="human-authored", author="test",
        )
        self.assertEqual(ordinary["data"]["validation_status"], "valid", ordinary)
        self.assertEqual(
            self.service.execute("get_record", record_id="requirement-shared-meaning")["data"]["record"]["metadata"]["authority"]["kind"],
            "foundation",
        )

    def test_classification_path_rejects_protected_aliases(self):
        records = self.root / "knowledge/nodes/records.json"
        before_records = records.read_bytes()
        git_dir = self.root / ".git"
        git_dir.mkdir()
        git_file = git_dir / "config"
        git_file.write_text("original\n", encoding="utf-8")
        evidence = self.root / "design-note.md"
        evidence.write_text("evidence\n", encoding="utf-8")
        code = self.root / "src/tooling/scl/foundations.py"
        code.parent.mkdir(parents=True)
        code.write_text("trusted\n", encoding="utf-8")
        generated = self.root / "TRACEABILITY.md"
        generated.write_text("generated\n", encoding="utf-8")
        config = json.loads((self.root / "imk.json").read_text(encoding="utf-8"))
        config["sources"] = [{"alias": "note", "path": "classification/evidence.json", "ref": "note-1"}]
        (self.root / "classification").mkdir()
        (self.root / "classification/evidence.json").write_text("cited\n", encoding="utf-8")
        (self.root / "imk.json").write_bytes(json_bytes(config))
        blocked = [
            "../outside.json",
            "knowledge/nodes/records.json",
            "knowledge/nodes/../nodes/records.json",
            ".git/config",
            ".scl/receipts/forged.json",
            "TRACEABILITY.md",
            "docs/REQUIREMENTS-developer.md",
            "imk.json",
            "src/tooling/scl/foundations.py",
            "classification/evidence.json",
            "design-note.md",
        ]
        for relative in blocked:
            config["classification"] = relative
            (self.root / "imk.json").write_bytes(json_bytes(config))
            result = ModelService(self.root).execute(
                "put_classification", document={"groups": [], "assignments": []}, expected_classification_revision="x",
            )
            self.assertEqual(result["findings"][0]["rule"], "storage.path", relative)
        self.assertFalse((self.root.parent / "outside.json").exists())
        self.assertEqual(records.read_bytes(), before_records)
        self.assertEqual(git_file.read_text(encoding="utf-8"), "original\n")
        self.assertEqual(evidence.read_text(encoding="utf-8"), "evidence\n")
        self.assertEqual(code.read_text(encoding="utf-8"), "trusted\n")
        self.assertEqual(generated.read_text(encoding="utf-8"), "generated\n")
        self.assertEqual((self.root / "classification/evidence.json").read_text(encoding="utf-8"), "cited\n")
        link = self.root / "classification.json"
        link.unlink()
        link.symlink_to(git_file)
        config["classification"] = "classification.json"
        (self.root / "imk.json").write_bytes(json_bytes(config))
        aliased = ModelService(self.root).execute(
            "put_classification", document={"groups": [], "assignments": []}, expected_classification_revision="x",
        )
        self.assertEqual(aliased["findings"][0]["rule"], "storage.path")
        self.assertEqual(git_file.read_text(encoding="utf-8"), "original\n")
        link.unlink()
        (self.root / "classification.json").write_bytes((EXAMPLE / "classification.json").read_bytes())
        nested = self.root / "via"
        nested.symlink_to(self.root / "classification", target_is_directory=True)
        config["classification"] = "via/labels.json"
        (self.root / "imk.json").write_bytes(json_bytes(config))
        through = ModelService(self.root).execute(
            "put_classification", document={"groups": [], "assignments": []}, expected_classification_revision="x",
        )
        self.assertEqual(through["findings"][0]["rule"], "storage.path")
        self.assertFalse((self.root / "classification/labels.json").exists())
        config.pop("sources")
        config["classification"] = "classification/labels.json"
        (self.root / "imk.json").write_bytes(json_bytes(config))
        fresh = ModelService(self.root)
        current = fresh.execute("get_classification")["data"]
        self.assertIsNone(current["document"])
        stored = fresh.execute(
            "put_classification",
            document=json.loads((EXAMPLE / "classification.json").read_text(encoding="utf-8")),
            expected_classification_revision=current["revision"],
        )
        self.assertEqual(stored["status"], "ok", stored)
        self.assertEqual(stored["data"]["path"], "classification/labels.json")
        self.assertEqual(records.read_bytes(), before_records)
        self.assertEqual(git_file.read_text(encoding="utf-8"), "original\n")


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


class CoherenceTests(unittest.TestCase):
    """Issues 35–38. OQ-003 through OQ-006 stay open; these checks are the candidate behaviour."""

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name) / "project"
        write_project(self.root)
        self.service = ModelService(self.root)
        self.revision = self.service.execute("get_model_revision")["model_revision"]

    def tearDown(self):
        self.tmp.cleanup()

    def commit(self, proposal_id):
        before = JsonStorage(self.root).load()
        self.revision = self.service.execute("get_model_revision")["model_revision"]
        preview = self.service.execute("preview_change", proposal_id=proposal_id, reviewer="test-reviewer")
        self.assertEqual(preview["data"]["validation_status"], "valid", preview)
        approved = self.service.execute(
            "approve_change", proposal_id=proposal_id, identity="test-reviewer", expected_revision=self.revision,
        )
        self.assertEqual(approved["status"], "ok", approved)
        committed = self.service.execute("commit_change", proposal_id=proposal_id, expected_revision=self.revision)
        self.assertEqual(committed["status"], "ok", committed)
        archives = legacy_archives(self.root, before)
        if archives:
            committed["data"]["legacy_archives"] = archives
        self.revision = committed["model_revision"]
        return committed

    def propose(self, title, changes):
        result = self.service.execute(
            "propose_change", title=title, changes=changes,
            expected_revision=self.service.execute("get_model_revision")["model_revision"],
            origin="human-authored", author="test",
        )
        self.assertEqual(result["data"]["validation_status"], "valid", result)
        return result

    def repin(self, realisation, revision, compatibility):
        """Install a legacy pin as pre-existing data; pins are no longer authored (#69)."""
        install_pin(self.root, realisation, revision, compatibility)

    def test_revision_pins_keep_historical_content_and_evidence(self):
        before = self.service.execute("get_record", record_id="requirement-shared-meaning")["data"]["record"]["description"]
        local = self.propose("Local research note", [{
            "op": "update_record", "id": "requirement-research-local",
            "patch": {"description": "Research note revised locally."},
        }])
        self.assertNotIn("legacy_archives", self.commit(local["data"]["proposal_id"])["data"])
        self.assertFalse((self.root / "revisions").exists())
        base = Path(self.tmp.name) / "base"
        shutil.copytree(self.root, base)
        changed = "Reviewed foundation wording."
        flagged = self.propose("Explicit foundation edit", [{
            "op": "update_record", "id": "requirement-shared-meaning", "foundation_change": True,
            "patch": {"description": changed},
        }])
        # The service writes no foundation snapshot (#69), and the reviewed transition replays exactly.
        before_loaded = JsonStorage(self.root).load()
        revision = self.service.execute("get_model_revision")["model_revision"]
        self.service.execute("approve_change", proposal_id=flagged["data"]["proposal_id"], identity="test-reviewer",
                             expected_revision=revision)
        done = self.service.execute("commit_change", proposal_id=flagged["data"]["proposal_id"], expected_revision=revision)
        self.assertEqual(done["status"], "ok", done)
        self.assertNotIn("foundation_revisions", done["data"])
        self.assertFalse((self.root / "revisions").exists())
        self.assertEqual(verify_transition(base, self.root, self.service.approval), [])
        # Legacy input for the reads below: archives as the earlier candidate wrote them.
        info = legacy_archives(self.root, before_loaded)
        self.assertNotEqual(info["before"], info["after"])
        for key in ("before", "after"):
            payload = (self.root / "revisions" / f"{info[key]}.json").read_bytes()
            self.assertEqual(hashlib.sha256(payload).hexdigest(), info[key])
        old = self.service.execute("get_record", record_id="requirement-shared-meaning", revision=info["before"])
        new = self.service.execute("get_record", record_id="requirement-shared-meaning", revision=info["after"])
        self.assertEqual(old["data"]["record"]["description"], before)
        self.assertEqual(new["data"]["record"]["description"], changed)
        self.assertEqual(new["data"]["revision"], info["after"])
        live = self.service.execute("get_record", record_id="requirement-shared-meaning")["data"]["record"]
        self.assertEqual(live["description"], changed)
        self.assertIn("metadata", live)
        missing = self.service.execute("get_record", record_id="requirement-shared-meaning", revision="rev-2026-12-06")
        self.assertEqual(missing["findings"][0]["rule"], "revision.unavailable")
        self.assertNotIn("record", missing["data"])
        unavailable = self.service.execute(
            "get_record", record_id="requirement-shared-meaning", realisation="realisation-book",
        )
        self.assertEqual(unavailable["findings"][0]["rule"], "revision.unavailable")
        local_read = self.service.execute(
            "get_record", record_id="requirement-research-local", realisation="realisation-research",
        )
        self.assertEqual(local_read["status"], "ok", local_read)
        self.assertIn("metadata", local_read["data"]["record"])
        unknown = self.service.execute(
            "analyse_impact", record_id="requirement-shared-meaning", change_kind="revision",
        )["data"]
        self.assertIn("realisation-book", unknown["unknown"])
        self.assertNotIn("realisation-book", unknown["affected"])
        self.assertIn("realisation-research", unknown["affected"])
        self.assertFalse(unknown["pins_rewritten"])
        self.repin("realisation-book", info["before"], "compatible")
        breaking = self.service.execute(
            "analyse_impact", record_id="requirement-shared-meaning", change_kind="revision",
        )["data"]
        self.assertIn("realisation-book", breaking["affected"])
        self.assertNotIn("realisation-book", breaking["unknown"])
        self.repin("realisation-book", info["after"], "compatible")
        matching = self.service.execute(
            "analyse_impact", record_id="requirement-shared-meaning", change_kind="revision",
        )["data"]
        self.assertNotIn("realisation-book", matching["affected"])
        self.assertNotIn("realisation-book", matching["unknown"])
        self.assertIn("realisation-research", matching["affected"])
        self.repin("realisation-book", "rev-missing", "compatible")
        again = self.service.execute(
            "analyse_impact", record_id="requirement-shared-meaning", change_kind="revision",
        )["data"]
        self.assertIn("realisation-book", again["unknown"])
        self.assertNotIn("realisation-book", again["affected"])
        self.repin("realisation-research", info["after"], "exact")
        self.repin("realisation-book", info["before"], "compatible")
        research = self.service.execute(
            "get_record", record_id="requirement-shared-meaning", realisation="realisation-research",
        )
        book = self.service.execute(
            "get_record", record_id="requirement-shared-meaning", realisation="realisation-book",
        )
        self.assertEqual(research["data"]["record"]["description"], changed)
        self.assertEqual(book["data"]["record"]["description"], before)
        self.repin("realisation-book", info["after"], "compatible")
        book_now = self.service.execute(
            "get_record", record_id="requirement-shared-meaning", realisation="realisation-book",
        )
        research_still = self.service.execute(
            "get_record", record_id="requirement-shared-meaning", realisation="realisation-research",
        )
        self.assertEqual(book_now["data"]["record"]["description"], changed)
        self.assertEqual(research_still["data"]["record"]["description"], changed)
        pins = {
            item["from"]: item["pin"]["revision"]
            for item in json.loads((self.root / "knowledge/relationships/links.json").read_text())
            if item["type"] == "references"
        }
        self.assertEqual(pins["realisation-verification"], "rev-contract-0")
        untouched = self.service.execute(
            "get_record", record_id="requirement-shared-meaning", realisation="realisation-verification",
        )
        self.assertEqual(untouched["findings"][0]["rule"], "revision.unavailable")
        files = sorted(path.name for path in (self.root / "revisions").glob("*.json"))
        quiet = self.propose("Status without a new contract", [{
            "op": "update_record", "id": "requirement-shared-meaning", "foundation_change": True,
            "patch": {
                "status": "partial",
                "metadata": {"gaps": "Acceptance is unchanged, so this is not a new contract revision."},
            },
        }])
        self.assertNotIn("legacy_archives", self.commit(quiet["data"]["proposal_id"])["data"])
        self.assertEqual(sorted(path.name for path in (self.root / "revisions").glob("*.json")), files)

    def test_entity_linkage_derives_the_domain_surface(self):
        scopes = self.service.execute("validate_scopes")["data"]
        surface = {item["id"]: item for item in scopes["linkage_surface"]}
        pair = surface["linkage-scripture-narrative"]
        self.assertEqual(pair["endpoints"], ["requirement-book-local", "requirement-research-local"])
        self.assertEqual(pair["domains"], ["domain-narrative", "domain-scripture"])
        self.assertEqual(pair["relations"], 2)
        nary = surface["linkage-irreducible"]
        self.assertEqual(sorted(nary["endpoints"]), [
            "requirement-book-local", "requirement-research-local", "requirement-worship-local",
        ])
        self.assertEqual(nary["domains"], ["domain-narrative", "domain-scripture", "domain-worship"])
        self.assertEqual(nary["relations"], 1)
        meanings = {
            relation["meaning"]
            for relation in self.service.execute("get_record", record_id="linkage-scripture-narrative")["data"]["record"]["metadata"]["relations"]
        }
        self.assertEqual(meanings, {"cites", "illustrates"})
        second = self.propose("Second entity pair in the same domains", [
            {"op": "add_record", "record": {
                "id": "requirement-scripture-again", "type": "Requirement", "name": "Scripture again",
                "description": "A second scripture requirement shall stay a distinct endpoint.",
                "status": "planned",
                "metadata": {
                    "basis": "stated",
                    "acceptance": "Given domain scripture, this requirement is not the first research note.",
                    "authority": {"context": "realisation-research", "kind": "realisation"},
                },
            }},
            {"op": "add_relationship", "relationship": {
                "type": "specifies", "from": "requirement-scripture-again", "to": "model-research",
                "rationale": "The second scripture requirement reaches the research intent.",
            }},
            {"op": "add_relationship", "relationship": {
                "type": "owned_by", "from": "requirement-scripture-again", "to": "domain-scripture",
                "rationale": "The second scripture requirement belongs to the scripture domain.",
            }},
            {"op": "add_record", "record": {
                "id": "requirement-narrative-again", "type": "Requirement", "name": "Narrative again",
                "description": "A second narrative requirement shall stay a distinct endpoint.",
                "status": "planned",
                "metadata": {
                    "basis": "stated",
                    "acceptance": "Given domain narrative, this requirement is not the book note.",
                    "authority": {"context": "realisation-book", "kind": "realisation"},
                },
            }},
            {"op": "add_relationship", "relationship": {
                "type": "specifies", "from": "requirement-narrative-again", "to": "model-book",
                "rationale": "The second narrative requirement reaches the book intent.",
            }},
            {"op": "add_relationship", "relationship": {
                "type": "owned_by", "from": "requirement-narrative-again", "to": "domain-narrative",
                "rationale": "The second narrative requirement belongs to the narrative domain.",
            }},
            {"op": "add_record", "record": {
                "id": "linkage-second-pair", "type": "Linkage", "name": "Second scripture narrative pair",
                "description": "Another entity pair in the same two domains.",
                "status": "planned",
                "metadata": {
                    "basis": "stated",
                    "endpoints": ["requirement-narrative-again", "requirement-scripture-again"],
                    "relations": [
                        {"from": "requirement-scripture-again", "to": "requirement-narrative-again",
                         "meaning": "grounds", "rationale": "The second pair has its own direction and meaning."},
                        {"from": "requirement-narrative-again", "to": "requirement-scripture-again",
                         "meaning": "answers", "rationale": "The reverse direction stays on the same linkage."},
                    ],
                },
            }},
        ])
        self.commit(second["data"]["proposal_id"])
        model = self.service.execute("validate_model")
        self.assertEqual(model["status"], "ok", model)
        self.assertFalse(any(item.rule == "linkage.pair" for item in structural_findings(JsonStorage(self.root).load())))
        refreshed = {item["id"]: item for item in self.service.execute("validate_scopes")["data"]["linkage_surface"]}
        self.assertEqual(refreshed["linkage-second-pair"]["domains"], ["domain-narrative", "domain-scripture"])
        self.assertEqual(sorted(refreshed["linkage-second-pair"]["endpoints"]), [
            "requirement-narrative-again", "requirement-scripture-again",
        ])
        self.assertNotEqual(sorted(refreshed["linkage-scripture-narrative"]["endpoints"]), sorted(refreshed["linkage-second-pair"]["endpoints"]))
        nodes = json.loads((self.root / "knowledge/nodes/records.json").read_text())
        for node in nodes:
            if node["id"] == "linkage-scripture-narrative":
                node["metadata"]["endpoints"] = ["domain-narrative", "domain-scripture"]
                node["metadata"]["relations"] = [
                    {"from": "domain-scripture", "to": "domain-narrative", "meaning": "cites", "rationale": "Domain endpoints remain a valid surface."},
                ]
        (self.root / "knowledge/nodes/records.json").write_bytes(json_bytes(nodes))
        loaded = JsonStorage(self.root).load()
        self.assertFalse(any(item.rule == "linkage.endpoint" for item in structural_findings(loaded)))
        # Iteration 4 (#50): a domain endpoint is a legacy shortcut unless the domain is the subject.
        self.assertIn("linkage.domain-endpoint", {item.rule for item in structural_findings(loaded)})
        for node in nodes:
            if node["id"] == "linkage-scripture-narrative":
                node["metadata"]["domain_subject_reason"] = "The two disciplines themselves are compared here."
        (self.root / "knowledge/nodes/records.json").write_bytes(json_bytes(nodes))
        self.assertNotIn("linkage.domain-endpoint", {item.rule for item in structural_findings(JsonStorage(self.root).load())})
        for node in nodes:
            if node["id"] == "linkage-scripture-narrative":
                node["metadata"].pop("domain_subject_reason")
        for node in nodes:
            if node["id"] == "linkage-scripture-narrative":
                node["metadata"]["endpoints"] = ["requirement-delivery-local", "requirement-book-local"]
                node["metadata"]["relations"] = [{
                    "from": "requirement-delivery-local", "to": "requirement-book-local",
                    "meaning": "uses", "rationale": "Delivery has no owning domain in this fixture.",
                }]
        (self.root / "knowledge/nodes/records.json").write_bytes(json_bytes(nodes))
        # Iteration 4 (#50): an unowned endpoint is shared meaning, reported, not given an owner.
        findings = structural_findings(JsonStorage(self.root).load())
        self.assertFalse(any(item.rule == "linkage.endpoint" for item in findings))
        surface = {item["id"]: item for item in self.service.execute("validate_scopes")["data"]["linkage_surface"]}
        self.assertEqual(surface["linkage-scripture-narrative"]["unowned"], ["requirement-delivery-local"])

    def test_proposition_carries_claims_without_becoming_a_requirement(self):
        warrants = [
            {"kind": "empirical", "grounds": ["requirement-shared-meaning"]},
            {"kind": "deduction", "grounds": ["requirement-shared-meaning"]},
            {"kind": "revelation", "grounds": ["requirement-shared-meaning"]},
        ]
        proposed = self.propose("Observation and unresolved claim", [
            {"op": "add_record", "record": {
                "id": "proposition-observed-reading", "type": "Proposition", "name": "Observed reading",
                "description": "An observation stays a proposition.",
                "status": "planned",
                "metadata": {
                    "basis": "stated",
                    "authority": {"context": "realisation-research", "kind": "realisation"},
                    "epistemic": {
                        "statement_type": "observation",
                        "warrant": {"kind": "empirical", "grounds": ["requirement-shared-meaning"]},
                        "warrants": warrants,
                        "adoption": "provisional",
                    },
                },
            }},
            {"op": "add_relationship", "relationship": {
                "type": "owned_by", "from": "proposition-observed-reading", "to": "domain-scripture",
                "rationale": "The observation is owned by the scripture domain.",
            }},
            {"op": "add_record", "record": {
                "id": "proposition-unresolved-claim", "type": "Proposition", "name": "Unresolved claim",
                "description": "An unresolved claim is not adopted and is not a requirement.",
                "status": "planned",
                "metadata": {
                    "basis": "stated",
                    "epistemic": {
                        "statement_type": "hypothesis",
                        "warrant": {"kind": "unresolved", "grounds": []},
                        "adoption": "undetermined",
                    },
                },
            }},
        ])
        self.commit(proposed["data"]["proposal_id"])
        self.assertEqual(self.service.execute("validate_model")["status"], "ok")
        observed = self.service.execute("get_record", record_id="proposition-observed-reading")["data"]["record"]
        self.assertEqual(observed["type"], "Proposition")
        self.assertEqual(observed["metadata"]["epistemic"]["statement_type"], "observation")
        self.assertEqual(len(observed["metadata"]["epistemic"]["warrants"]), 3)
        unresolved = self.service.execute("get_record", record_id="proposition-unresolved-claim")["data"]["record"]
        self.assertEqual(unresolved["metadata"]["epistemic"]["warrant"]["kind"], "unresolved")
        self.assertNotIn("epistemic", self.service.execute("get_record", record_id="requirement-worship-local")["data"]["record"]["metadata"])
        hypothesis = self.service.execute("get_record", record_id="decision-adopted-hypothesis")["data"]["record"]
        self.assertEqual(hypothesis["metadata"]["epistemic"]["warrant"]["kind"], "coherence")
        with tempfile.TemporaryDirectory() as tmp:
            root = seed(Path(tmp) / "project")
            (root / "meta").mkdir()
            (root / "meta" / "open-questions.md").write_text(
                "# Open questions\n\nThis is the only independent list. Refer to a question by its ID.\n",
                encoding="utf-8",
            )
            service = ModelService(root)
            revision = service.execute("get_model_revision")["model_revision"]
            rejected = service.execute(
                "propose_change", title="Proposition on 2.0.0",
                changes=[{"op": "add_record", "record": {
                    "id": "proposition-observation", "type": "Proposition", "name": "Observation",
                    "description": "A claim that is not valid on 2.0.0.", "metadata": {"basis": "stated"},
                }}],
                expected_revision=revision, origin="human-authored", author="test",
            )
            self.assertTrue(any("Proposition" in item["message"] for item in rejected["data"]["validation_findings"]))

    def test_realisation_scope_includes_consumed_foundation_records(self):
        self.assertEqual(self.service.execute("validate_classification")["data"]["validation_status"], "valid")
        added = self.propose("Unreferenced foundation", [
            {"op": "add_record", "foundation_change": True, "record": {
                "id": "foundation-other", "type": "Foundation", "name": "Other context",
                "description": "A foundation the book realisation does not reference.",
                "status": "planned", "metadata": {"basis": "stated"},
            }},
            {"op": "add_record", "foundation_change": True, "record": {
                "id": "requirement-other-meaning", "type": "Requirement", "name": "Other meaning",
                "description": "The other foundation shall stay outside the book consumer.",
                "status": "planned",
                "metadata": {
                    "basis": "stated",
                    "acceptance": "Given the book realisation, this requirement is outside its reference set.",
                    "authority": {"context": "foundation-other", "kind": "foundation"},
                },
            }},
            {"op": "add_relationship", "foundation_change": True, "relationship": {
                "type": "specifies", "from": "requirement-other-meaning", "to": "model-book",
                "rationale": "The requirement is attached so the candidate reaches an intent.",
            }},
        ])
        committed = self.commit(added["data"]["proposal_id"])
        current = self.service.execute("get_classification")["data"]
        early = deepcopy(current["document"])
        early["groups"].append({
            "id": "book.early", "namespace": "book", "name": "early",
            "entity_types": ["Requirement"], "realisations": ["realisation-book"],
            "labels": ["noted"], "min": 0, "max": 1,
        })
        early["assignments"].append({"group": "book.early", "record": "requirement-shared-meaning", "labels": ["noted"]})
        unresolved = self.service.execute(
            "put_classification", document=early, expected_classification_revision=current["revision"],
        )
        self.assertTrue(any(item["rule"] == "classification.context" for item in unresolved["findings"]), unresolved)
        # Foundations are revisioned independently: adding foundation-other does
        # not change foundation-shared, whose current revision is still minted.
        info = committed["data"]["legacy_archives"]
        self.assertEqual(set(info["foundations"]), {"foundation-other"})
        shared = archive(self.root)  # legacy input: the unchanged foundation's archive already exists
        self.assertEqual(shared, info["current"]["foundation-shared"])
        self.repin("realisation-book", shared, "compatible")
        self.repin("realisation-research", shared, "exact")
        current = self.service.execute("get_classification")["data"]
        before_revision = self.service.execute("get_model_revision")["model_revision"]
        document = deepcopy(current["document"])
        document["groups"].extend([
            {
                "id": "book.marker", "namespace": "book", "name": "marker",
                "entity_types": ["Requirement"], "realisations": ["realisation-book"],
                "labels": ["noted"], "min": 1, "max": 1,
            },
            {
                "id": "research.marker", "namespace": "research", "name": "marker",
                "entity_types": ["Requirement"], "realisations": ["realisation-research"],
                "labels": ["open"], "min": 0, "max": 1,
            },
        ])
        document["assignments"].extend([
            {"group": "book.marker", "record": "requirement-shared-meaning", "labels": ["noted"]},
            {"group": "book.marker", "record": "requirement-book-local", "labels": ["noted"]},
            {"group": "research.marker", "record": "requirement-shared-meaning", "labels": ["open"]},
        ])
        stored = self.service.execute(
            "put_classification", document=document, expected_classification_revision=current["revision"],
        )
        self.assertEqual(stored["status"], "ok", stored)
        self.assertEqual(self.service.execute("get_model_revision")["model_revision"], before_revision)
        checked = self.service.execute("validate_classification")
        self.assertEqual(checked["data"]["validation_status"], "valid", checked)
        labels = {
            (item["group"], item["record"]): item["labels"]
            for item in self.service.execute("get_classification")["data"]["document"]["assignments"]
        }
        self.assertEqual(labels[("book.marker", "requirement-shared-meaning")], ["noted"])
        self.assertEqual(labels[("research.marker", "requirement-shared-meaning")], ["open"])
        outside = deepcopy(document)
        outside["assignments"].append({"group": "book.marker", "record": "requirement-research-local", "labels": ["noted"]})
        refused = self.service.execute(
            "put_classification", document=outside,
            expected_classification_revision=self.service.execute("get_classification")["data"]["revision"],
        )
        self.assertTrue(any(item["rule"] == "classification.scope" for item in refused["findings"]))
        other = deepcopy(document)
        other["assignments"].append({"group": "book.marker", "record": "requirement-other-meaning", "labels": ["noted"]})
        refused_other = self.service.execute(
            "put_classification", document=other,
            expected_classification_revision=self.service.execute("get_classification")["data"]["revision"],
        )
        self.assertTrue(any(item["rule"] == "classification.scope" for item in refused_other["findings"]))
        missing = deepcopy(document)
        missing["assignments"] = [
            item for item in missing["assignments"] if item["record"] != "requirement-book-local" or item["group"] != "book.marker"
        ]
        refused_missing = self.service.execute(
            "put_classification", document=missing,
            expected_classification_revision=self.service.execute("get_classification")["data"]["revision"],
        )
        self.assertTrue(any(
            item["rule"] == "classification.cardinality" and item["record_id"] == "requirement-book-local"
            for item in refused_missing["findings"]
        ))
        self.assertFalse(any(item["record_id"] == "requirement-other-meaning" for item in refused_missing["findings"]))

    def test_skill_does_not_treat_a_recorded_identity_as_authentication(self):
        text = (ROOT / ".kiro/skills/intent-modelling/SKILL.md").read_text(encoding="utf-8")
        self.assertIn("A recorded reviewer identity is not authentication.", text)
        self.assertIn("Do not fabricate a human approval or a signature.", text)


if __name__ == "__main__":
    unittest.main()
