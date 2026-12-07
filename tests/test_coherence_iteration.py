"""Candidate behaviour for the second coherence iteration.

OQ-003 through OQ-007 stay open. These tests check the reversible candidate.
A passing validator is not a claim that natural-language wording is true.
"""

from __future__ import annotations

import asyncio
import hashlib
import json
import subprocess
import sys
import tempfile
import unittest
from copy import deepcopy
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from coherent_fixture import write_project
from test_service import ROOT

sys.path.insert(0, str(ROOT / "src" / "tooling"))
from scl.domain import canonical
from scl.foundations import resolved_context
from scl.model import structural_findings
from scl.service import ModelService
from scl.storage import JsonStorage, json_bytes

HARNESS = ROOT / "tests" / "historical_harness.py"
CHECKER = ROOT / "tests" / "acceptance_marker.py"


class IterationTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name) / "project"
        write_project(self.root)
        self.service = ModelService(self.root)
        self.revision = self.service.execute("get_model_revision")["model_revision"]

    def tearDown(self):
        self.tmp.cleanup()

    def commit(self, proposal_id):
        self.revision = self.service.execute("get_model_revision")["model_revision"]
        preview = self.service.execute("preview_change", proposal_id=proposal_id, reviewer="test-reviewer")
        self.assertEqual(preview["data"]["validation_status"], "valid", preview)
        approved = self.service.execute(
            "approve_change", proposal_id=proposal_id, identity="test-reviewer", expected_revision=self.revision,
        )
        self.assertEqual(approved["status"], "ok", approved)
        committed = self.service.execute("commit_change", proposal_id=proposal_id, expected_revision=self.revision)
        self.assertEqual(committed["status"], "ok", committed)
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

    def repin(self, realisation, revision, compatibility="compatible"):
        proposed = self.propose(f"Pin {realisation} {compatibility}", [
            {"op": "remove_relationship", "id": f"{realisation}-references-foundation-shared",
             "reason": "Replace the pin with a stored or explicit revision."},
            {"op": "add_relationship", "relationship": {
                "type": "references", "from": realisation, "to": "foundation-shared",
                "rationale": "The realisation now pins a chosen foundation contract.",
                "pin": {"revision": revision, "compatibility": compatibility},
            }},
        ])
        return self.commit(proposed["data"]["proposal_id"])

    def tree(self):
        found = {}
        for path in self.root.rglob("*"):
            if path.is_symlink() or not path.is_file():
                continue
            found[path.relative_to(self.root).as_posix()] = hashlib.sha256(path.read_bytes()).hexdigest()
        return found

    def write_revision(self, payload: bytes) -> str:
        digest = hashlib.sha256(payload).hexdigest()
        directory = self.root / "revisions"
        directory.mkdir(exist_ok=True)
        (directory / f"{digest}.json").write_bytes(payload)
        return digest

    def test_revision_digest_rejects_corrupt_shape_identity_and_alias(self):
        changed = self.propose("Foundation wording", [{
            "op": "update_record", "id": "requirement-shared-meaning", "foundation_change": True,
            "patch": {"description": "Reviewed foundation wording."},
        }])
        info = self.commit(changed["data"]["proposal_id"])["data"]["foundation_revisions"]
        original = self.service.execute("get_record", record_id="requirement-shared-meaning", revision=info["after"])
        self.assertEqual(original["status"], "ok", original)
        self.assertEqual(original["data"]["record"]["description"], "Reviewed foundation wording.")
        before = self.tree()
        again = self.service.execute("get_record", record_id="requirement-shared-meaning", revision=info["after"])
        self.assertEqual(again["status"], "ok", again)
        self.assertEqual(self.tree(), before)

        path = self.root / "revisions" / f"{info['after']}.json"
        self.repin("realisation-book", info["after"], "compatible")
        path.write_bytes(path.read_bytes() + b" ")
        corrupt = self.service.execute("get_record", record_id="requirement-shared-meaning", revision=info["after"])
        self.assertEqual(corrupt["findings"][0]["rule"], "revision.corrupt")
        self.assertNotIn("record", corrupt["data"])
        impact = self.service.execute(
            "analyse_impact", record_id="requirement-shared-meaning", change_kind="revision",
        )["data"]
        self.assertIn("realisation-book", impact["invalid"])
        self.assertNotIn("realisation-book", impact["unknown"])
        self.assertNotIn("realisation-book", impact["affected"])
        path.write_bytes(path.read_bytes()[:-1])

        stored = json.loads(path.read_text(encoding="utf-8"))
        key = "requirement-shared-meaning"
        stored["records"][key]["id"] = "requirement-other"
        identity = self.write_revision(canonical(stored))
        mismatched = self.service.execute("get_record", record_id=key, revision=identity)
        self.assertEqual(mismatched["findings"][0]["rule"], "revision.identity")
        self.assertNotIn("record", mismatched["data"])
        stored["records"][key]["id"] = key
        stored["revision"] = "0" * 64
        envelope = self.write_revision(canonical(stored))
        embedded = self.service.execute("get_record", record_id=key, revision=envelope)
        self.assertEqual(embedded["findings"][0]["rule"], "revision.identity")

        malformed = self.write_revision(b"{not-json")
        shaped = self.service.execute("get_record", record_id=key, revision=malformed)
        self.assertEqual(shaped["findings"][0]["rule"], "revision.shape")
        self.assertNotIn("record", shaped["data"])

        absent = self.service.execute("get_record", record_id=key, revision="a" * 64)
        self.assertEqual(absent["findings"][0]["rule"], "revision.unavailable")
        self.assertEqual(absent["findings"][0]["message"], "Pinned revision is not available. The live record was not returned.")
        self.assertNotIn("record", absent["data"])

        directory = self.root / "revisions"
        moved = self.root / "revisions-store"
        directory.rename(moved)
        directory.symlink_to(moved.name)
        aliased = self.service.execute("get_record", record_id=key, revision=info["after"])
        self.assertEqual(aliased["findings"][0]["rule"], "revision.alias")
        self.assertNotIn("record", aliased["data"])
        directory.unlink()
        moved.rename(directory)
        target = directory / f"{info['after']}.json"
        held = directory / "held.json"
        target.rename(held)
        target.symlink_to(held.name)
        file_alias = self.service.execute("get_record", record_id=key, revision=info["after"])
        self.assertEqual(file_alias["findings"][0]["rule"], "revision.alias")
        target.unlink()
        held.rename(target)

        legacy_document = json.loads(target.read_text(encoding="utf-8"))
        legacy_document.pop("format", None)
        legacy_document.pop("relationships", None)
        legacy_document.pop("endpoints", None)
        legacy_document.pop("sources", None)
        legacy_document.pop("legacy", None)
        legacy_id = self.write_revision(canonical(legacy_document))
        self.repin("realisation-book", legacy_id, "compatible")
        legacy = self.service.execute(
            "analyse_impact", record_id=key, change_kind="revision",
        )["data"]
        self.assertNotIn("realisation-book", legacy["affected"])
        self.assertIn("realisation-book", legacy["unknown"])
        self.assertTrue(any("legacy contract projection" in item for item in legacy["uncertainty"]))
        quiet = self.tree()
        self.service.execute("get_record", record_id=key, revision=legacy_id)
        self.service.execute("analyse_impact", record_id=key, change_kind="revision")
        self.assertEqual(self.tree(), quiet)

    def test_context_follows_dependencies_and_keeps_the_old_pin(self):
        self.assertEqual(self.service.execute("validate_model")["status"], "ok")
        self.assertEqual(self.service.execute("validate_classification")["data"]["validation_status"], "valid")
        added = self.propose("Unconsumed foundation requirement", [
            {"op": "add_record", "foundation_change": True, "record": {
                "id": "requirement-aside", "type": "Requirement", "name": "Aside meaning",
                "description": "The aside shall stay outside a realisation that does not depend on it.",
                "status": "planned",
                "metadata": {
                    "basis": "stated",
                    "acceptance": "Given closure, a book consumer does not receive this requirement.",
                    "authority": {"context": "foundation-shared", "kind": "foundation"},
                },
            }},
            {"op": "add_relationship", "foundation_change": True, "relationship": {
                "type": "specifies", "from": "requirement-aside", "to": "model-shared",
                "rationale": "The aside requirement reaches the shared intent.",
            }},
        ])
        committed = self.commit(added["data"]["proposal_id"])
        pinned = committed["data"]["foundation_revisions"]["after"]
        stored_aside = json.loads((self.root / "revisions" / f"{pinned}.json").read_text())["records"]["requirement-aside"]
        self.assertIn("acceptance", stored_aside["metadata"])
        self.assertNotIn("basis", stored_aside["metadata"])

        def assign(record_id):
            current = self.service.execute("get_classification")["data"]
            document = deepcopy(current["document"])
            document["groups"] = [item for item in document["groups"] if item["id"] != "book.aside"]
            document["assignments"] = [item for item in document["assignments"] if item.get("group") != "book.aside"]
            document["groups"].append({
                "id": "book.aside", "namespace": "book", "name": "aside",
                "entity_types": ["Requirement"], "realisations": ["realisation-book"],
                "labels": ["noted"], "min": 0, "max": 1,
            })
            document["assignments"].append({"group": "book.aside", "record": record_id, "labels": ["noted"]})
            return self.service.execute(
                "put_classification", document=document, expected_classification_revision=current["revision"],
            )

        refused = assign("requirement-aside")
        self.assertTrue(any(item["rule"] == "classification.context" for item in refused["findings"]), refused)
        shared = assign("requirement-shared-meaning")
        self.assertTrue(any(item["rule"] == "classification.context" for item in shared["findings"]), shared)
        selected = self.propose("Whole foundation context", [{
            "op": "update_record", "id": "realisation-book",
            "patch": {"metadata": {"context_selection": "foundation"}},
        }])
        self.commit(selected["data"]["proposal_id"])
        included = assign("requirement-aside")
        self.assertTrue(any(item["rule"] == "classification.context" for item in included["findings"]), included)
        invalid = self.service.execute(
            "propose_change", title="Invalid context selection",
            changes=[{"op": "update_record", "id": "realisation-book",
                      "patch": {"metadata": {"context_selection": "all"}}}],
            expected_revision=self.service.execute("get_model_revision")["model_revision"],
            origin="human-authored", author="test",
        )
        self.assertEqual(invalid["data"]["validation_status"], "invalid", invalid)
        self.assertTrue(any(item["rule"] == "realisation.context" for item in invalid["data"]["validation_findings"]))
        nodes_path = self.root / "knowledge/nodes/records.json"
        original_nodes = nodes_path.read_bytes()
        nodes = json.loads(original_nodes)
        for node in nodes:
            if node["id"] == "realisation-book":
                node["metadata"]["context_selection"] = "all"
        nodes_path.write_bytes(json_bytes(nodes))
        findings = structural_findings(JsonStorage(self.root).load())
        self.assertTrue(any(item.rule == "realisation.context" for item in findings))
        blocked = assign("requirement-book-local")
        self.assertTrue(any(item["rule"] == "classification.scope" for item in blocked["findings"]), blocked)
        nodes_path.write_bytes(original_nodes)
        restored = self.propose("Restore closure", [{
            "op": "update_record", "id": "realisation-book",
            "patch": {"metadata": {"context_selection": "closure"}},
        }])
        self.commit(restored["data"]["proposal_id"])
        self.repin("realisation-book", pinned)
        shared_now = assign("requirement-shared-meaning")
        self.assertEqual(shared_now["status"], "ok", shared_now)
        selected_now = self.propose("Whole foundation after the pin", [{
            "op": "update_record", "id": "realisation-book",
            "patch": {"metadata": {"context_selection": "foundation"}},
        }])
        self.commit(selected_now["data"]["proposal_id"])
        included_now = assign("requirement-aside")
        self.assertEqual(included_now["status"], "ok", included_now)
        closed = self.propose("Closure after the pin", [{
            "op": "update_record", "id": "realisation-book",
            "patch": {"metadata": {"context_selection": "closure"}},
        }])
        self.commit(closed["data"]["proposal_id"])
        later = self.propose("Later dependency", [
            {"op": "add_record", "foundation_change": True, "record": {
                "id": "requirement-later", "type": "Requirement", "name": "Later meaning",
                "description": "The later requirement shall not enter an older pin.",
                "status": "planned",
                "metadata": {
                    "basis": "stated",
                    "acceptance": "Given the older pin, this requirement is absent.",
                    "authority": {"context": "foundation-shared", "kind": "foundation"},
                },
            }},
            {"op": "add_relationship", "foundation_change": True, "relationship": {
                "type": "specifies", "from": "requirement-later", "to": "model-shared",
                "rationale": "The later requirement reaches the shared intent.",
            }},
            {"op": "add_relationship", "relationship": {
                "type": "depends_on", "from": "requirement-book-local", "to": "requirement-later",
                "rationale": "The book note starts to depend on the later requirement.",
            }},
            {"op": "add_relationship", "foundation_change": True, "relationship": {
                "type": "depends_on", "from": "requirement-aside", "to": "requirement-shared-meaning",
                "rationale": "The aside now depends on the shared requirement.",
            }},
        ])
        self.commit(later["data"]["proposal_id"])
        loaded = JsonStorage(self.root).load()
        context = resolved_context(loaded, "realisation-book")
        self.assertIn("requirement-book-local", context)
        self.assertIn("requirement-shared-meaning", context)
        self.assertNotIn("requirement-aside", context)
        self.assertNotIn("requirement-later", context)
        # Iteration 4: the book now depends on requirement-later, but the old pin
        # does not hold it. That is an incomplete context, not "outside" and not live.
        outside = self.service.execute("get_record", record_id="requirement-later", realisation="realisation-book")
        self.assertEqual(outside["findings"][0]["rule"], "revision.incomplete")
        self.assertNotIn("record", outside["data"])
        historical = self.service.execute(
            "get_record", record_id="requirement-shared-meaning", realisation="realisation-book",
        )
        self.assertEqual(historical["data"]["revision"], pinned)
        conflict = self.service.execute(
            "get_record", record_id="requirement-shared-meaning",
            realisation="realisation-book", revision="b" * 64,
        )
        self.assertEqual(conflict["findings"][0]["rule"], "revision.conflict")
        self.assertNotIn("record", conflict["data"])
        impact = self.service.execute(
            "analyse_impact", record_id="requirement-shared-meaning", change_kind="revision",
        )["data"]
        # Iteration 4 projection: a record's meaning is its body and the edges
        # leaving it. requirement-aside gaining a depends_on into it does not
        # change requirement-shared-meaning, so the compatible pin is not affected.
        self.assertNotIn("realisation-book", impact["affected"])
        found = self.service.execute("find_records", query="requirement-", realisation="realisation-book", limit=100)
        identities = {item["id"] for item in found["data"]["items"]}
        self.assertIn("requirement-shared-meaning", identities)
        self.assertNotIn("requirement-later", identities)
        self.assertNotIn("requirement-research-local", identities)
        self.assertFalse(found["data"]["context"]["complete"])
        self.assertEqual(found["data"]["context"]["unavailable"], ["requirement-later"])
        trace = self.service.execute("get_trace", record_id="requirement-later", realisation="realisation-book")
        self.assertEqual(trace["findings"][0]["rule"], "revision.incomplete")
        before_move = self.service.execute("find_records", realisation="realisation-book", limit=1)["data"]["context"]
        moved = self.propose("Move book membership", [{
            "op": "update_record", "id": "requirement-book-local",
            "patch": {"metadata": {"authority": {"context": "realisation-research", "kind": "realisation"}}},
        }])
        # Iteration 4: moving a consumer-local record is not foundation meaning.
        self.assertNotIn("foundation_revisions", self.commit(moved["data"]["proposal_id"])["data"])
        # Iteration 4: membership follows the live local baseline. Moving a local
        # record is a local edit: it leaves the book and changes the local revision.
        kept = resolved_context(JsonStorage(self.root).load(), "realisation-book")
        self.assertNotIn("requirement-book-local", kept)
        after_move = self.service.execute("find_records", realisation="realisation-book", limit=1)["data"]["context"]
        self.assertNotEqual(after_move["local_revision"], before_move["local_revision"])
        self.assertEqual(after_move["pins"], before_move["pins"])
        arrived = self.propose("New book local", [
            {"op": "add_record", "record": {
                "id": "requirement-book-arrived", "type": "Requirement", "name": "Arrived book note",
                "description": "A new book note shall not enter the older pin.",
                "status": "planned",
                "metadata": {
                    "basis": "stated",
                    "acceptance": "Given the older pin, this note is not a member.",
                    "authority": {"context": "realisation-book", "kind": "realisation"},
                },
            }},
            {"op": "add_relationship", "relationship": {
                "type": "specifies", "from": "requirement-book-arrived", "to": "model-book",
                "rationale": "The new book note reaches the book intent.",
            }},
        ])
        self.commit(arrived["data"]["proposal_id"])
        # A newly authored local-only record is a member at once.
        self.assertIn("requirement-book-arrived", resolved_context(JsonStorage(self.root).load(), "realisation-book"))

    def test_epistemic_slots_keep_a_claim_apart_from_its_label(self):
        bare = self.service.execute(
            "propose_change", title="Contrary without grounds",
            changes=[{"op": "add_record", "record": {
                "id": "proposition-contrary-bare", "type": "Proposition", "name": "Bare contrary",
                "description": "A contrary warrant with no ground.",
                "status": "planned",
                "metadata": {
                    "basis": "stated",
                    "epistemic": {
                        "statement_type": "hypothesis",
                        "warrant": {"kind": "contrary", "grounds": []},
                        "adoption": "rejected",
                    },
                },
            }}],
            expected_revision=self.revision, origin="human-authored", author="test",
        )
        self.assertTrue(any(item["rule"] == "epistemic.grounds" for item in bare["data"]["validation_findings"]), bare)
        claims = self.propose("Split claim and working definition", [
            {"op": "add_record", "record": {
                "id": "proposition-created-order", "type": "Proposition", "name": "Created order hypothesis",
                "description": "Created physical order is relational at its foundation.",
                "status": "planned",
                "metadata": {
                    "basis": "stated",
                    "epistemic": {
                        "statement_type": "hypothesis",
                        "role": "working hypothesis",
                        "applicability": "created physical order",
                        "warrant": {"kind": "coherence", "grounds": ["requirement-shared-meaning"]},
                        "adoption": "provisional",
                    },
                },
            }},
            {"op": "add_record", "record": {
                "id": "proposition-coherence-truth", "type": "Proposition", "name": "Coherence is not truth",
                "description": "A coherent account is thereby true.",
                "status": "planned",
                "metadata": {
                    "basis": "stated",
                    "epistemic": {
                        "statement_type": "hypothesis",
                        "role": "rejected claim",
                        "applicability": "accounts of created order",
                        "warrant": {"kind": "contrary", "grounds": ["proposition-created-order"]},
                        "adoption": "rejected",
                    },
                },
            }},
            {"op": "add_record", "record": {
                "id": "proposition-runtime-definition", "type": "Proposition", "name": "Runtime order definition",
                "description": "the operating, non-conscious created relational order that expresses itself materially; not all that exists",
                "status": "planned",
                "metadata": {
                    "basis": "stated",
                    "epistemic": {
                        "statement_type": "definition",
                        "role": "working definition",
                        "applicability": "created runtime order",
                        "warrant": {"kind": "unresolved", "grounds": []},
                        "adoption": "undetermined",
                    },
                },
            }},
            {"op": "add_relationship", "relationship": {
                "type": "depends_on", "from": "proposition-coherence-truth", "to": "proposition-created-order",
                "rationale": "The rejected claim is a distinct statement from the hypothesis.",
            }},
        ])
        self.commit(claims["data"]["proposal_id"])
        self.assertEqual(self.service.execute("validate_model")["status"], "ok")
        rejected = self.service.execute("get_record", record_id="proposition-coherence-truth")["data"]["record"]
        # The claim itself is the description; rejection is adoption, not the negated claim.
        self.assertEqual(rejected["description"], "A coherent account is thereby true.")
        self.assertNotIn("statement", rejected["metadata"])
        self.assertEqual(rejected["metadata"]["epistemic"]["adoption"], "rejected")
        defined = self.service.execute("get_record", record_id="proposition-runtime-definition")["data"]["record"]
        self.assertEqual(defined["metadata"]["epistemic"]["statement_type"], "definition")
        self.assertEqual(defined["metadata"]["epistemic"]["adoption"], "undetermined")
        warrant = self.propose("Warrant changes the contract", [{
            "op": "update_record", "id": "requirement-shared-meaning", "foundation_change": True,
            "patch": {"metadata": {"epistemic": {
                "statement_type": "hypothesis",
                "warrant": {"kind": "coherence", "grounds": ["requirement-shared-meaning"]},
                "adoption": "provisional",
            }}},
        }])
        self.assertIn("foundation_revisions", self.commit(warrant["data"]["proposal_id"])["data"])
        files = sorted(path.name for path in (self.root / "revisions").glob("*.json"))
        quiet = self.propose("Status does not mint a revision", [{
            "op": "update_record", "id": "requirement-shared-meaning", "foundation_change": True,
            "patch": {"status": "partial", "metadata": {"gaps": "The acceptance text is unchanged."}},
        }])
        self.assertNotIn("foundation_revisions", self.commit(quiet["data"]["proposal_id"])["data"])
        self.assertEqual(sorted(path.name for path in (self.root / "revisions").glob("*.json")), files)

    def test_retired_endpoint_is_visible_and_pair_check_stays_opt_in(self):
        nodes = json.loads((self.root / "knowledge/nodes/records.json").read_text())
        for node in nodes:
            if node["id"] == "requirement-book-local":
                node["status"] = "retired"
        (self.root / "knowledge/nodes/records.json").write_bytes(json_bytes(nodes))
        findings = structural_findings(JsonStorage(self.root).load())
        self.assertTrue(any(item.rule == "linkage.endpoint" and "retired" in item.message for item in findings))
        self.assertFalse(any(item.rule == "linkage.pair" for item in findings))

    def test_historical_harness_executes_the_pinned_acceptance(self):
        marker = "marker alpha"
        acceptance = "Given the pinned contract, marker alpha remains the acceptance criterion."
        proposed = self.propose("Record the acceptance check", [{
            "op": "update_record", "id": "requirement-shared-meaning", "foundation_change": True,
            "patch": {"metadata": {
                "acceptance": acceptance,
                "verification": {
                    "harness": "tests/historical_harness.py",
                    "checker": "tests/acceptance_marker.py",
                    "marker": marker,
                },
            }},
        }])
        info = self.commit(proposed["data"]["proposal_id"])["data"]["foundation_revisions"]
        snapshot = json.loads((self.root / "revisions" / f"{info['after']}.json").read_text())
        self.assertEqual(snapshot["records"]["requirement-shared-meaning"]["metadata"]["verification"]["marker"], marker)
        before = self.tree()

        def run(revision, expected):
            completed = subprocess.run(
                [sys.executable, str(HARNESS), "--root", str(self.root), "--record", "requirement-shared-meaning",
                 "--revision", revision, "--checker", str(CHECKER), "--marker", expected],
                capture_output=True, text=True, check=False,
            )
            payload = json.loads(completed.stdout)
            return completed.returncode, payload

        positive, positive_body = run(info["after"], marker)
        self.assertEqual(positive, 0, positive_body)
        self.assertEqual(positive_body["actual"], acceptance)
        self.assertEqual(positive_body["writes"], False)
        negative, negative_body = run(info["after"], "marker beta")
        self.assertEqual(negative, 1, negative_body)
        self.assertEqual(self.tree(), before)
        moved = self.propose("Change the acceptance", [{
            "op": "update_record", "id": "requirement-shared-meaning", "foundation_change": True,
            "patch": {"metadata": {
                "acceptance": "Given the new contract, marker beta is the later criterion.",
                "verification": {"harness": "tests/historical_harness.py", "checker": "tests/acceptance_marker.py", "marker": "marker beta"},
            }},
        }])
        newer = self.commit(moved["data"]["proposal_id"])["data"]["foundation_revisions"]["after"]
        still, still_body = run(info["after"], marker)
        self.assertEqual(still, 0, still_body)
        self.assertEqual(still_body["actual"], acceptance)
        triage, triage_body = run(newer, marker)
        self.assertEqual(triage, 1, triage_body)
        self.assertNotEqual(triage_body["actual"], acceptance)
        unrelated = self.propose("Unrelated local note", [{
            "op": "update_record", "id": "requirement-book-local",
            "patch": {"description": "A local book note changed after the historical pin."},
        }])
        self.commit(unrelated["data"]["proposal_id"])
        untouched, untouched_body = run(info["after"], marker)
        self.assertEqual(untouched, 0, untouched_body)
        self.assertEqual(untouched_body["actual"], acceptance)
        self.repin("realisation-research", newer, "exact")
        current = self.service.execute(
            "get_record", record_id="requirement-shared-meaning", realisation="realisation-research",
        )
        self.assertEqual(current["data"]["record"]["metadata"]["acceptance"], "Given the new contract, marker beta is the later criterion.")
        old = self.service.execute("get_record", record_id="requirement-shared-meaning", revision=info["after"])
        self.assertEqual(old["data"]["record"]["metadata"]["acceptance"], acceptance)
        path = self.root / "revisions" / f"{newer}.json"
        path.write_bytes(path.read_bytes() + b" ")
        broken, broken_body = run(newer, "marker beta")
        self.assertEqual(broken, 3, broken_body)
        self.assertEqual(broken_body["rule"], "revision.corrupt")
        text = HARNESS.read_text(encoding="utf-8")
        self.assertIn("This harness is not a general execution adapter.", text)

    def test_scoped_reads_stay_on_the_verified_slice(self):
        old = self.service.execute("get_record", record_id="requirement-shared-meaning")["data"]["record"]["description"]
        changed = self.propose("Foundation wording for scoped reads", [{
            "op": "update_record", "id": "requirement-shared-meaning", "foundation_change": True,
            "patch": {"description": "Reviewed foundation wording."},
        }])
        info = self.commit(changed["data"]["proposal_id"])["data"]["foundation_revisions"]
        self.repin("realisation-book", info["before"], "compatible")
        selected = self.propose("Book reads the whole pinned foundation", [{
            "op": "update_record", "id": "realisation-book",
            "patch": {"metadata": {"context_selection": "foundation"}},
        }])
        self.commit(selected["data"]["proposal_id"])
        quiet = self.tree()
        historical = self.service.execute(
            "get_record", record_id="requirement-shared-meaning", realisation="realisation-book",
        )
        self.assertEqual(historical["status"], "ok", historical)
        self.assertEqual(historical["data"]["record"]["description"], old)
        self.assertEqual(historical["data"]["revision"], info["before"])
        # The pinned body keeps the live shape but only semantic metadata.
        self.assertNotIn("basis", historical["data"]["record"]["metadata"])
        self.assertNotIn("provenance", historical["data"]["record"]["metadata"])
        live = self.service.execute("get_record", record_id="requirement-shared-meaning")
        self.assertEqual(live["data"]["record"]["description"], "Reviewed foundation wording.")
        found = self.service.execute("find_records", query=old, realisation="realisation-book", limit=100)
        self.assertEqual(
            [item["description"] for item in found["data"]["items"] if item["id"] == "requirement-shared-meaning"],
            [old],
        )
        missed = self.service.execute(
            "find_records", query="Reviewed foundation wording.", realisation="realisation-book", limit=100,
        )
        self.assertNotIn("requirement-shared-meaning", {item["id"] for item in missed["data"]["items"]})
        foreign = self.service.execute(
            "get_record", record_id="requirement-research-local", realisation="realisation-book",
        )
        self.assertEqual(foreign["findings"][0]["rule"], "revision.context")
        self.assertNotIn("record", foreign["data"])
        traced = self.service.execute(
            "get_trace", record_id="requirement-shared-meaning", realisation="realisation-book",
        )
        self.assertIn("model-shared", {item["id"] for item in traced["data"]["records"]["items"]})
        self.assertEqual(self.tree(), quiet)
        completed = subprocess.run(
            [sys.executable, str(ROOT / "imk"), "--root", str(self.root), "api", "get_record", "--json",
             json.dumps({"record_id": "requirement-shared-meaning", "realisation": "realisation-book"})],
            capture_output=True, text=True, check=False,
        )
        self.assertEqual(completed.returncode, 0, completed.stderr)
        self.assertEqual(json.loads(completed.stdout), historical)
        try:
            from mcp import Client
        except ImportError:
            Client = None
        if Client is not None:
            from scl.mcp_server import create_server

            async def run():
                server = create_server(self.root)
                async with Client(server) as client:
                    via_mcp = await client.call_tool(
                        "scl_get_record",
                        {"record_id": "requirement-shared-meaning", "realisation": "realisation-book"},
                    )
                    self.assertEqual(via_mcp.structured_content, historical)

            asyncio.run(run())
        later = self.propose("Later refinement outside the pin", [
            {"op": "add_record", "foundation_change": True, "record": {
                "id": "requirement-later", "type": "Requirement", "name": "Later meaning",
                "description": "The later requirement shall not enter an older trace.",
                "status": "planned",
                "metadata": {
                    "basis": "stated",
                    "acceptance": "Given the older pin, this requirement is absent from the trace.",
                    "authority": {"context": "foundation-shared", "kind": "foundation"},
                },
            }},
            {"op": "add_relationship", "foundation_change": True, "relationship": {
                "type": "specifies", "from": "requirement-later", "to": "model-shared",
                "rationale": "The later requirement reaches the shared intent.",
            }},
            {"op": "add_relationship", "foundation_change": True, "relationship": {
                "type": "refines", "from": "requirement-shared-meaning", "to": "requirement-later",
                "rationale": "A later refinement must not enter the older pin.",
            }},
        ])
        self.commit(later["data"]["proposal_id"])
        traced_again = self.service.execute(
            "get_trace", record_id="requirement-shared-meaning", realisation="realisation-book",
        )
        self.assertNotIn("requirement-later", {item["id"] for item in traced_again["data"]["records"]["items"]})
        self.assertIn("model-shared", {item["id"] for item in traced_again["data"]["records"]["items"]})
        other = self.propose("Second foundation at its own revision", [
            {"op": "add_record", "foundation_change": True, "record": {
                "id": "foundation-other", "type": "Foundation", "name": "Other context",
                "description": "A second foundation with its own pin.",
                "status": "planned", "metadata": {"basis": "stated"},
            }},
            {"op": "add_record", "foundation_change": True, "record": {
                "id": "requirement-other-meaning", "type": "Requirement", "name": "Other meaning",
                "description": "Other historical wording.",
                "status": "planned",
                "metadata": {
                    "basis": "stated",
                    "acceptance": "Given the other foundation, this wording stays on its own pin.",
                    "authority": {"context": "foundation-other", "kind": "foundation"},
                },
            }},
            {"op": "add_relationship", "foundation_change": True, "relationship": {
                "type": "specifies", "from": "requirement-other-meaning", "to": "model-shared",
                "rationale": "The other requirement reaches the shared intent.",
            }},
        ])
        other_rev = self.commit(other["data"]["proposal_id"])["data"]["foundation_revisions"]["after"]
        pinned_other = self.propose("Pin the other foundation", [{
            "op": "add_relationship", "relationship": {
                "type": "references", "from": "realisation-book", "to": "foundation-other",
                "rationale": "The book realisation pins the other foundation at its own revision.",
                "pin": {"revision": other_rev, "compatibility": "exact"},
            },
        }])
        self.commit(pinned_other["data"]["proposal_id"])
        self.assertEqual(self.service.execute("validate_model")["status"], "ok")
        self.assertFalse(any(
            item.rule == "realisation.pin"
            for item in structural_findings(JsonStorage(self.root).load())
        ))
        other_read = self.service.execute(
            "get_record", record_id="requirement-other-meaning", realisation="realisation-book",
        )
        self.assertEqual(other_read["data"]["record"]["description"], "Other historical wording.")
        still_old = self.service.execute(
            "get_record", record_id="requirement-shared-meaning", realisation="realisation-book",
        )
        self.assertEqual(still_old["data"]["record"]["description"], old)
        moved = self.propose("Move shared meaning out of the foundation", [{
            "op": "update_record", "id": "requirement-shared-meaning", "foundation_change": True,
            "patch": {"metadata": {"authority": {"context": "realisation-book", "kind": "realisation"}}},
        }])
        self.commit(moved["data"]["proposal_id"])
        after_move = self.service.execute(
            "get_record", record_id="requirement-shared-meaning", realisation="realisation-book",
        )
        self.assertEqual(after_move["data"]["record"]["description"], old)
        self.assertEqual(
            self.service.execute("get_record", record_id="requirement-shared-meaning")["data"]["record"]["metadata"]["authority"]["context"],
            "realisation-book",
        )
        missing_pin = self.propose("Mark the other pin unavailable", [
            {"op": "remove_relationship", "id": "realisation-book-references-foundation-other",
             "reason": "Replace the other foundation pin with one that does not resolve."},
            {"op": "add_relationship", "relationship": {
                "type": "references", "from": "realisation-book", "to": "foundation-other",
                "rationale": "The other foundation pin is now a name, not a stored revision.",
                "pin": {"revision": "rev-missing", "compatibility": "compatible"},
            }},
        ])
        self.commit(missing_pin["data"]["proposal_id"])
        for operation, params in (
            ("get_record", {"record_id": "requirement-other-meaning", "realisation": "realisation-book"}),
            ("find_records", {"query": "Other historical wording.", "realisation": "realisation-book", "limit": 20}),
            ("get_trace", {"record_id": "requirement-other-meaning", "realisation": "realisation-book"}),
        ):
            missing = self.service.execute(operation, **params)
            self.assertEqual(missing["findings"][0]["rule"], "revision.unavailable", missing)
            self.assertNotIn("record", missing["data"])
            self.assertNotIn("items", missing.get("data", {}))
        impact = self.service.execute(
            "analyse_impact", record_id="requirement-other-meaning", change_kind="revision",
        )["data"]
        self.assertIn("realisation-book", impact["unknown"])
        self.assertNotIn("realisation-book", impact["affected"])
        nodes_path = self.root / "knowledge/nodes/records.json"
        nodes = json.loads(nodes_path.read_text(encoding="utf-8"))
        for node in nodes:
            if node["id"] == "realisation-book":
                node["metadata"]["context_selection"] = "all"
        nodes_path.write_bytes(json_bytes(nodes))
        malformed = self.service.execute(
            "find_records", query=old, realisation="realisation-book", limit=20,
        )
        self.assertEqual(malformed["findings"][0]["rule"], "realisation.context", malformed)
        self.assertNotIn("items", malformed["data"])


if __name__ == "__main__":
    unittest.main()
