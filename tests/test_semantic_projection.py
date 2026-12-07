"""Fourth coherence review, Slice A (#46, #47): metamodel-owned semantic projection,
independent per-foundation revisions, source-byte identity and one description field.

A passing test is evidence for this candidate contract only. OQ-004 stays open.
"""

from __future__ import annotations

import json
import subprocess
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import test_coherence_iteration as iteration
from legacy_pins import archive
from test_service import ROOT

sys.path.insert(0, str(ROOT / "src" / "tooling"))
from scl.domain import canonical
from scl.foundations import context_view, projection_identity, semantic_projection
from scl.storage import JsonStorage, json_bytes

FOUNDATION = {"context": "foundation-shared", "kind": "foundation"}
OTHER = {"context": "foundation-other", "kind": "foundation"}


def _requirement(record_id, description, authority, **metadata):
    return {
        "id": record_id, "type": "Requirement", "name": record_id.replace("-", " ").title(),
        "description": description, "status": "planned",
        "metadata": {"basis": "stated", "acceptance": f"Given the context, {record_id} has one meaning.",
                     "authority": authority, **metadata},
    }


def _edge(kind, source, target, foundation=False):
    change = {"op": "add_relationship", "relationship": {
        "type": kind, "from": source, "to": target, "rationale": f"{source} {kind} {target} for the projection review.",
    }}
    if foundation:
        change["foundation_change"] = True
    return change


class ProjectionTests(unittest.TestCase):
    setUp = iteration.IterationTests.setUp
    tearDown = iteration.IterationTests.tearDown
    commit = iteration.IterationTests.commit
    propose = iteration.IterationTests.propose
    repin = iteration.IterationTests.repin
    tree = iteration.IterationTests.tree
    write_revision = iteration.IterationTests.write_revision

    def current(self, foundation="foundation-shared"):
        return self.service.execute("get_record", record_id=foundation)["data"]["foundation_revision"]

    def changed(self, title, changes):
        """Commit and return the foundations whose meaning changed (empty when none)."""
        data = self.commit(self.propose(title, changes)["data"]["proposal_id"])["data"]
        return set(data.get("legacy_archives", {}).get("foundations", {}))

    def attempt(self, title, changes):
        return self.service.execute(
            "propose_change", title=title, changes=changes,
            expected_revision=self.service.execute("get_model_revision")["model_revision"],
            origin="human-authored", author="test",
        )["data"]

    def add_other(self):
        self.changed("Second foundation", [
            {"op": "add_record", "foundation_change": True, "record": {
                "id": "foundation-other", "type": "Foundation", "name": "Other context",
                "description": "An independent foundation.", "status": "planned", "metadata": {"basis": "stated"},
            }},
            {"op": "add_record", "foundation_change": True,
             "record": _requirement("requirement-other-meaning", "Other meaning.", OTHER)},
            _edge("specifies", "requirement-other-meaning", "model-shared", foundation=True),
        ])

    # -- independent revisions: what must NOT change a foundation digest ----

    def test_unrelated_and_consumer_edits_do_not_churn_a_foundation(self):
        self.add_other()
        # Legacy input (#69): the archive exists from the earlier candidate; pinning writes nothing.
        shared = archive(self.root)
        self.assertEqual(shared, self.current())
        self.repin("realisation-book", shared)
        steps = [
            ("Unrelated foundation edit", [{
                "op": "update_record", "id": "requirement-other-meaning", "foundation_change": True,
                "patch": {"description": "Other meaning, reworded."}}], {"foundation-other"}),
            ("Consumer-local edit", [{
                "op": "update_record", "id": "requirement-book-local",
                "patch": {"description": "Book note, reworded."}}], set()),
            ("Consumer selection edit", [{
                "op": "update_record", "id": "realisation-book",
                "patch": {"metadata": {"context_selection": "foundation"}}}], set()),
            ("Consumer adds a dependency into the foundation", [
                _edge("depends_on", "requirement-research-local", "model-shared")], set()),
            ("Consumer record moves between realisations", [{
                "op": "update_record", "id": "requirement-worship-local",
                "patch": {"metadata": {"authority": {"context": "realisation-book", "kind": "realisation"}}}}], set()),
            ("Operational metadata on a foundation record", [{
                "op": "update_record", "id": "requirement-shared-meaning", "foundation_change": True,
                "patch": {"metadata": {"gaps": ["Wording review is still pending."]}}}], set()),
        ]
        for title, changes, expected in steps:
            with self.subTest(title):
                self.assertEqual(self.changed(title, changes), expected)
                self.assertEqual(self.current(), shared)
        self.repin("realisation-research", shared)
        self.assertEqual(self.current(), shared)
        view = context_view(JsonStorage(self.root).load(), "realisation-book")
        self.assertEqual(view["pins"]["foundation-shared"], shared)
        self.assertEqual(view["projections"]["foundation-shared"]["format"], "scl-foundation-v2")

    # -- what MUST change it ------------------------------------------------

    def test_semantic_changes_mint_a_new_foundation_revision(self):
        steps = [
            ("Warrant", [{"op": "update_record", "id": "requirement-shared-meaning", "foundation_change": True,
                          "patch": {"metadata": {"epistemic": {
                              "statement_type": "hypothesis", "adoption": "provisional",
                              "warrant": {"kind": "coherence", "grounds": ["requirement-shared-meaning"]}}}}}]),
            ("Ownership", [_edge("owned_by", "requirement-shared-meaning", "domain-scripture", foundation=True)]),
            ("Foundation relationship", [_edge("refines", "requirement-shared-meaning", "requirement-research-local",
                                               foundation=True)]),
            ("Endpoint retirement", [
                {"op": "add_record", "record": {
                    "id": "actor-editor", "type": "Actor", "name": "Editor", "description": "Replaces the author.",
                    "status": "planned", "metadata": {"basis": "stated"}}},
                _edge("involves", "model-shared", "actor-editor", foundation=True),
                {"op": "retire_record", "id": "actor-author", "superseded_by": "actor-editor",
                 "reason": "The author role is replaced by the editor role."}]),
        ]
        seen = {self.current()}
        for title, changes in steps:
            with self.subTest(title):
                self.assertEqual(self.changed(title, changes), {"foundation-shared"})
                self.assertNotIn(self.current(), seen)
                seen.add(self.current())
        stored = json.loads((self.root / "revisions" / f"{self.current()}.json").read_text(encoding="utf-8"))
        self.assertEqual(stored["endpoints"]["actor-author"], {"id": "actor-author", "type": "Actor", "retired": True})
        self.assertEqual(stored["foundation"], "foundation-shared")
        projection = semantic_projection(JsonStorage(self.root).load())
        self.assertEqual(stored["projection"], projection_identity(projection))
        for record in stored["records"].values():
            self.assertNotIn("status", record)
            self.assertNotIn("basis", record.get("metadata", {}))
            self.assertNotIn("provenance", record.get("metadata", {}))

    def test_retired_foundation_record_is_semantic_retirement(self):
        before = self.current()
        changed = self.changed("Retire shared meaning", [
            {"op": "add_record", "foundation_change": True,
             "record": _requirement("requirement-shared-successor", "Successor meaning.", FOUNDATION)},
            _edge("specifies", "requirement-shared-successor", "model-shared", foundation=True),
            {"op": "retire_record", "id": "requirement-shared-meaning", "foundation_change": True,
             "superseded_by": "requirement-shared-successor", "reason": "The shared meaning is superseded by a successor."},
        ])
        self.assertEqual(changed, {"foundation-shared"})
        stored = json.loads((self.root / "revisions" / f"{self.current()}.json").read_text(encoding="utf-8"))
        self.assertTrue(stored["records"]["requirement-shared-meaning"]["retired"])
        self.assertNotEqual(self.current(), before)

    # -- the projection is owned by the metamodel ---------------------------

    def test_unclassified_fields_are_rejected_not_dropped(self):
        record = _requirement("requirement-coloured", "A record with an unknown field.", FOUNDATION, colour="red")
        rejected = self.attempt("Unknown metadata field", [
            {"op": "add_record", "foundation_change": True, "record": record},
            _edge("specifies", "requirement-coloured", "model-shared", foundation=True),
        ])
        self.assertIn(("projection.unclassified", "requirement-coloured"),
                      {(item["rule"], item["record_id"]) for item in rejected["validation_findings"]})
        meta_path = self.root / "knowledge" / "metamodel.json"
        meta = json.loads(meta_path.read_text(encoding="utf-8"))
        meta["semantic_projection"]["metadata"]["semantic"].append("colour")
        meta_path.write_bytes(json_bytes(meta))
        shipped = projection_identity(json.loads(
            (ROOT / "src" / "schemas" / "iomr-metamodel-2.1.0.json").read_text(encoding="utf-8"))["semantic_projection"])
        accepted = self.changed("Classified field", [
            {"op": "add_record", "foundation_change": True, "record": record},
            _edge("specifies", "requirement-coloured", "model-shared", foundation=True),
        ])
        self.assertEqual(accepted, {"foundation-shared"})
        stored = json.loads((self.root / "revisions" / f"{self.current()}.json").read_text(encoding="utf-8"))
        self.assertEqual(stored["records"]["requirement-coloured"]["metadata"]["colour"], "red")
        # Reclassifying a field is a new interpretation, recorded in the revision.
        self.assertNotEqual(stored["projection"], shipped)
        self.assertEqual(stored["projection"]["version"], shipped["version"])

    def test_missing_projection_is_explicit(self):
        meta_path = self.root / "knowledge" / "metamodel.json"
        meta = json.loads(meta_path.read_text(encoding="utf-8"))
        meta.pop("semantic_projection")
        meta_path.write_bytes(json_bytes(meta))
        result = self.service.execute("validate_model")
        self.assertIn("projection.missing", {item["rule"] for item in result["findings"]})
        plan = self.service.execute("plan_metamodel_migration", target="2.1.0")["data"]
        self.assertTrue(any("semantic_projection" in step for step in plan["steps"]))

    # -- one authoritative description --------------------------------------

    def test_statement_alias_equal_is_safe_divergent_needs_review(self):
        equal = _requirement("requirement-echo", "The echo claim.", FOUNDATION, statement="The echo claim.")
        self.changed("Legacy equal duplicate", [
            {"op": "add_record", "foundation_change": True, "record": equal},
            _edge("specifies", "requirement-echo", "model-shared", foundation=True),
        ])
        stored = json.loads((self.root / "revisions" / f"{self.current()}.json").read_text(encoding="utf-8"))
        self.assertNotIn("statement", stored["records"]["requirement-echo"]["metadata"])
        plan = self.service.execute("plan_metamodel_migration", target="2.1.0")["data"]["alias_migration"]
        self.assertEqual([item["id"] for item in plan["safe"]], ["requirement-echo"])
        self.assertEqual(plan["review"], [])
        digest = self.current()
        self.assertEqual(self.changed("Drop the redundant alias", plan["changes"]), set())
        self.assertNotIn("statement", self.service.execute("get_record", record_id="requirement-echo")["data"]["record"]["metadata"])
        self.assertEqual(self.current(), digest)
        divergent = self.attempt("Divergent alias", [{
            "op": "update_record", "id": "requirement-echo", "foundation_change": True,
            "patch": {"metadata": {"statement": "A different claim."}}}])
        self.assertIn("projection.alias", {item["rule"] for item in divergent["validation_findings"]})

    # -- envelope and foundation identity ------------------------------------

    def test_envelope_names_and_contains_only_its_foundation(self):
        self.add_other()
        shared, other = archive(self.root), self.current("foundation-other")
        self.repin("realisation-book", shared)
        document = json.loads((self.root / "revisions" / f"{shared}.json").read_text(encoding="utf-8"))
        cases = {}
        renamed = json.loads(json.dumps(document))
        renamed["foundation"] = "foundation-other"
        cases["revision.identity"] = renamed
        foreign = json.loads(json.dumps(document))
        foreign["records"]["requirement-book-local"] = {
            "id": "requirement-book-local", "type": "Requirement",
            "metadata": {"authority": {"context": "realisation-book", "kind": "realisation"}}}
        cases["revision.identity "] = foreign
        unnamed = json.loads(json.dumps(document))
        unnamed.pop("projection")
        cases["revision.shape"] = unnamed
        for rule, forged in cases.items():
            with self.subTest(rule):
                digest = self.write_revision(canonical(forged))
                result = self.service.execute("get_record", record_id="requirement-shared-meaning", revision=digest)
                self.assertEqual(result["findings"][0]["rule"], rule.strip())
        links = self.root / "knowledge" / "relationships" / "links.json"
        relationships = json.loads(links.read_text(encoding="utf-8"))
        for item in relationships:
            if item["id"] == "realisation-book-references-foundation-shared":
                item["pin"]["revision"] = other
        links.write_bytes(json_bytes(relationships))
        wrong = self.service.execute("get_record", record_id="requirement-shared-meaning", realisation="realisation-book")
        self.assertEqual(wrong["findings"][0]["rule"], "revision.foundation")

    # -- source bytes are identified, not copied -----------------------------

    def declare_and_cite(self, ref):
        (self.root / "docs").mkdir(exist_ok=True)
        (self.root / "docs" / "basis.md").write_text("# Basis\n\nShared meaning anchor.\n", encoding="utf-8")
        # Declaring a source makes evidence mandatory on every chain record.
        loaded = JsonStorage(self.root).load()
        cite = ["basis:docs/basis.md#Shared meaning anchor"]
        changes = [{"op": "declare_source", "source": {"alias": "basis", "path": "docs/basis.md", "ref": ref}}]
        for node in loaded.nodes:
            if node["type"] in {"Intent", "Outcome", "Model", "Requirement"}:
                change = {"op": "update_record", "id": node["id"], "patch": {"metadata": {"evidence": cite}}}
                if node.get("metadata", {}).get("authority", {}).get("kind") == "foundation":
                    change["foundation_change"] = True
                changes.append(change)
        self.changed("Declare and cite a source", changes)
        revision = self.current()
        self.repin("realisation-book", revision)
        return revision

    def test_source_change_is_detected_without_copying_bytes(self):
        revision = self.declare_and_cite("basis-v1")
        stored = json.loads((self.root / "revisions" / f"{revision}.json").read_text(encoding="utf-8"))
        [source] = stored["sources"]
        self.assertEqual(source["alias"], "basis")
        self.assertEqual(len(source["sha256"]), 64)
        self.assertNotIn("Shared meaning anchor.", json.dumps(stored["sources"]))
        read = self.service.execute("get_record", record_id="requirement-shared-meaning", realisation="realisation-book")
        self.assertEqual(read["data"]["context"]["sources"], {"foundation-shared:basis": "verified"})
        self.assertTrue(read["data"]["context"]["complete"])
        (self.root / "docs" / "basis.md").write_text("# Basis\n\nShared meaning anchor, revised.\n", encoding="utf-8")
        quiet = self.tree()
        changed = self.service.execute("get_record", record_id="requirement-shared-meaning", realisation="realisation-book")
        self.assertEqual(changed["status"], "ok", changed)
        self.assertEqual(changed["data"]["context"]["sources"], {"foundation-shared:basis": "changed"})
        self.assertFalse(changed["data"]["context"]["complete"])
        self.assertIn("source:basis", changed["data"]["context"]["unavailable"])
        self.assertEqual(self.tree(), quiet)
        # The live foundation now cites different bytes: a new revision, not a silent reuse.
        self.assertNotEqual(self.current(), revision)

    def test_source_resolves_from_an_immutable_git_ref(self):
        git = ["git", "-C", str(self.root), "-c", "user.name=test", "-c", "user.email=test@example.invalid"]
        subprocess.run(git[:3] + ["init", "-q"], check=True)
        (self.root / "docs").mkdir(exist_ok=True)
        (self.root / "docs" / "basis.md").write_text("# Basis\n\nShared meaning anchor.\n", encoding="utf-8")
        subprocess.run(git + ["add", "docs/basis.md"], check=True)
        subprocess.run(git + ["commit", "-q", "-m", "basis"], check=True)
        commit = subprocess.run(git + ["rev-parse", "HEAD"], check=True, capture_output=True, text=True).stdout.strip()
        self.declare_and_cite(commit)
        (self.root / "docs" / "basis.md").write_text("# Basis\n\nShared meaning anchor, revised.\n", encoding="utf-8")
        read = self.service.execute("get_record", record_id="requirement-shared-meaning", realisation="realisation-book")
        self.assertEqual(read["data"]["context"]["sources"], {"foundation-shared:basis": "verified-git"})
        self.assertTrue(read["data"]["context"]["complete"])


if __name__ == "__main__":
    unittest.main()
