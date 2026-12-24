"""Fourth coherence review, Slice C (#48, #50): epistemic dimensions and linkage identity.

Each test is a worked example for a candidate decision (OQ-003, OQ-005,
OQ-007). Passing it does not close the question; it is evidence for review.
A validator does not establish that any claim here is true.
"""

from __future__ import annotations

import json
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import test_coherence_iteration as iteration
from test_service import ROOT

sys.path.insert(0, str(ROOT / "src" / "tooling"))
from scl.foundations import context_view
from scl.storage import JsonStorage

RESEARCH = {"context": "realisation-research", "kind": "realisation"}
BOOK = {"context": "realisation-book", "kind": "realisation"}
FOUNDATION = {"context": "foundation-shared", "kind": "foundation"}
ROW = "manuscript:docs/manuscript.md#Status table row 4"
VERSE = "manuscript:docs/manuscript.md#Colossians 1:17"
WHY = "The grounds are cited for this exact claim and scope."


def _warrant(kind, grounds, **extra):
    return {"kind": kind, "grounds": grounds, "rationale": WHY, **extra}


def _claim(record_id, description, statement_type, adoption, warrants, authority=RESEARCH, kind="Proposition", **epistemic):
    return {
        "id": record_id, "type": kind, "name": record_id.split("-", 1)[1].replace("-", " ").capitalize(),
        "description": description, "status": "planned",
        "metadata": {"basis": "stated", "authority": authority, "epistemic": {
            "statement_type": statement_type, "adoption": adoption, "warrants": warrants, **epistemic,
        }},
    }


def _linkage(record_id, endpoints, relations, authority=None, **metadata):
    meta = {"basis": "stated", "endpoints": endpoints, "relations": relations, **metadata}
    if authority:
        meta["authority"] = authority
    return {"id": record_id, "type": "Linkage", "name": record_id.replace("-", " "),
            "description": f"Linkage {record_id}.", "status": "planned", "metadata": meta}


def _pair(source, target, meaning):
    return {"from": source, "to": target, "meaning": meaning, "rationale": f"{source} {meaning} {target}, stated by the author."}


class EpistemicLinkageTests(unittest.TestCase):
    setUp = iteration.IterationTests.setUp
    tearDown = iteration.IterationTests.tearDown
    commit = iteration.IterationTests.commit
    propose = iteration.IterationTests.propose
    repin = iteration.IterationTests.repin

    def attempt(self, title, changes):
        return self.service.execute(
            "propose_change", title=title, changes=changes,
            expected_revision=self.service.execute("get_model_revision")["model_revision"],
            origin="human-authored", author="test",
        )["data"]

    def rules(self, title, changes):
        return {(item["rule"], item["record_id"]) for item in self.attempt(title, changes)["validation_findings"]}

    def add(self, title, *records, extra=()):
        changes = [{"op": "add_record", "record": record, **({"foundation_change": True}
                    if record["metadata"].get("authority", {}).get("kind") == "foundation" else {})} for record in records]
        return self.commit(self.propose(title, changes + list(extra))["data"]["proposal_id"])

    def test_epistemic_adoption_is_optional(self):
        record = _claim("proposition-no-adoption", "A hypothesis remains a hypothesis.", "hypothesis",
                        "undetermined", [_warrant("unresolved", [])])
        record["metadata"]["epistemic"].pop("adoption")
        record.pop("status")
        self.add("Record a hypothesis without lifecycle labels", record)
        found = self.service.execute("get_record", record_id=record["id"])["data"]["record"]
        self.assertNotIn("status", found)
        self.assertNotIn("adoption", found["metadata"]["epistemic"])

    def declare_manuscript(self):
        """A manuscript source; declaring one makes evidence mandatory on chain records."""
        (self.root / "docs").mkdir(exist_ok=True)
        (self.root / "docs" / "manuscript.md").write_text(
            "# Manuscript\n\nStatus table row 4: working hypothesis.\n\nColossians 1:17 in him all things hold together.\n",
            encoding="utf-8",
        )
        changes = [{"op": "declare_source", "source": {"alias": "manuscript", "path": "docs/manuscript.md", "ref": "manuscript-v1"}}]
        for node in JsonStorage(self.root).load().nodes:
            if node["type"] in {"Intent", "Outcome", "Model", "Requirement"}:
                change = {"op": "update_record", "id": node["id"], "patch": {"metadata": {"evidence": [VERSE]}}}
                if node["metadata"].get("authority", {}).get("kind") == "foundation":
                    change["foundation_change"] = True
                changes.append(change)
        self.commit(self.propose("Declare the manuscript", changes)["data"]["proposal_id"])

    # -- #48 / OQ-005: stable dimensions, namespaced roles, uniform warrants --

    def test_worked_examples_keep_independent_dimensions(self):
        self.declare_manuscript()
        claims = [
            _claim("proposition-relational-primacy", "Created physical order is relational at its foundation.",
                   "hypothesis", "adopted", [_warrant("revelation", [VERSE], applicability="created physical order")],
                   applicability="created physical order", roles=["rs:working-hypothesis"], attribution=[ROW]),
            _claim("proposition-runtime-order", "the operating, non-conscious created relational order that expresses itself materially; not all that exists",
                   "definition", "undetermined", [_warrant("unresolved", [])], roles=["rs:working-definition"]),
            _claim("proposition-method-coherence", "Prefer the account that preserves every attested relation.",
                   "premise", "provisional", [_warrant("coherence", ["requirement-shared-meaning"])], roles=["rs:methodological-principle"]),
            _claim("proposition-mechanism-binding", "Relational binding is a candidate mechanism for persistence.",
                   "unknown", "undetermined", [_warrant("compatibility", [])], roles=["rs:mechanism-candidate"]),
            _claim("proposition-coherence-truth", "A coherent account is thereby true.",
                   "hypothesis", "rejected", [_warrant("contrary", ["proposition-method-coherence"])], roles=["rs:rejected-claim"]),
            # Non-research: a delivery assumption about software behaviour.
            _claim("proposition-rounding-assumption", "Totals are rounded half-even to two decimal places.",
                   "observation", "provisional", [_warrant("empirical", ["requirement-delivery-local"], applicability="invoice totals")],
                   authority=BOOK, roles=["delivery:assumption"], applicability="invoice totals"),
        ]
        self.add("Worked examples", *claims)
        self.assertEqual(self.service.execute("validate_model")["status"], "ok")
        for claim in claims:
            stored = self.service.execute("get_record", record_id=claim["id"])["data"]["record"]
            self.assertEqual(stored["description"], claim["description"])
            self.assertEqual(stored["metadata"]["epistemic"], claim["metadata"]["epistemic"])
        # Rejection is adoption of the claim, not assertion of its negation.
        rejected = self.service.execute("get_record", record_id="proposition-coherence-truth")["data"]["record"]
        self.assertEqual((rejected["description"], rejected["metadata"]["epistemic"]["adoption"]),
                         ("A coherent account is thereby true.", "rejected"))

    def test_formal_result_and_reality_hypothesis_are_distinct_linked_claims(self):
        self.add("Formal result and hypothesis",
                 _claim("proposition-model-result", "In the formal model, every bound state has a relational dual.",
                        "inference", "adopted", [_warrant("deduction", ["requirement-shared-meaning"], applicability="formal model only")],
                        applicability="formal model only"),
                 _claim("proposition-reality-hypothesis", "Created physical states have relational duals.",
                        "hypothesis", "provisional", [_warrant("coherence", ["proposition-model-result"], applicability="created physical order")],
                        applicability="created physical order"),
                 extra=[{"op": "add_relationship", "relationship": {
                     "type": "depends_on", "from": "proposition-reality-hypothesis", "to": "proposition-model-result",
                     "rationale": "The hypothesis extends the formal result beyond its model."}}])
        result = self.service.execute("get_record", record_id="proposition-model-result")["data"]["record"]["metadata"]["epistemic"]
        hypothesis = self.service.execute("get_record", record_id="proposition-reality-hypothesis")["data"]["record"]["metadata"]["epistemic"]
        self.assertNotEqual(result["applicability"], hypothesis["applicability"])
        self.assertNotEqual(result["adoption"], hypothesis["adoption"])
        impact = self.service.execute("analyse_impact", record_id="proposition-model-result", change_kind="contract")["data"]
        self.assertEqual(impact["affected"], ["proposition-reality-hypothesis"])

    def test_attribution_is_not_grounds(self):
        self.declare_manuscript()
        as_proof = _claim("proposition-row-proof", "Created physical order is relational at its foundation.",
                          "hypothesis", "provisional", [_warrant("coherence", [ROW])], attribution=[ROW])
        self.assertIn(("epistemic.attribution", "proposition-row-proof"), self.rules("Row as proof", [{"op": "add_record", "record": as_proof}]))
        anchored = dict(as_proof, metadata={**as_proof["metadata"], "epistemic": {
            **as_proof["metadata"]["epistemic"], "warrants": [_warrant("coherence", ["manuscript:docs/manuscript.md#Status table"])]}})
        self.assertIn(("epistemic.attribution", "proposition-row-proof"), self.rules("Same table, other anchor", [{"op": "add_record", "record": anchored}]))
        honest = _claim("proposition-row-attributed", "Created physical order is relational at its foundation.",
                        "hypothesis", "provisional", [_warrant("unresolved", [])], attribution=[ROW])
        self.add("Attributed, grounds unresolved", honest)
        stored = self.service.execute("get_record", record_id="proposition-row-attributed")["data"]["record"]["metadata"]["epistemic"]
        self.assertEqual((stored["attribution"], stored["warrants"][0]["kind"], stored["adoption"]), ([ROW], "unresolved", "provisional"))
        # Attribution is provenance, not a content dependency.
        self.assertNotIn("proposition-row-attributed",
                         self.service.execute("analyse_impact", record_id="requirement-shared-meaning", change_kind="contract")["data"]["affected"])

    def test_shape_rules_for_the_uniform_collection(self):
        bad = {
            "roles must be namespaced": _claim("proposition-a", "Claim a.", "hypothesis", "provisional",
                                               [_warrant("unresolved", [])], roles=["working hypothesis"]),
            "warrant needs a rationale": _claim("proposition-b", "Claim b.", "hypothesis", "provisional",
                                                [{"kind": "unresolved", "grounds": []}]),
            "warrants must be non-empty": _claim("proposition-c", "Claim c.", "hypothesis", "provisional", []),
            "target must be a record": _claim("proposition-d", "Claim d.", "hypothesis", "provisional",
                                              [_warrant("unresolved", [], target="proposition-missing")]),
            "positive kinds need grounds": _claim("proposition-e", "Claim e.", "hypothesis", "provisional",
                                                  [_warrant("empirical", [])]),
        }
        expected = {
            "roles must be namespaced": "epistemic.role", "warrant needs a rationale": "epistemic.warrant",
            "warrants must be non-empty": "epistemic.warrant", "target must be a record": "epistemic.warrant",
            "positive kinds need grounds": "epistemic.grounds",
        }
        for label, record in bad.items():
            with self.subTest(label):
                self.assertIn((expected[label], record["id"]), self.rules(label, [{"op": "add_record", "record": record}]))

    def test_earlier_shape_migrates_without_loss(self):
        legacy = {
            "statement_type": "hypothesis", "adoption": "adopted", "role": "working hypothesis",
            "applicability": "created physical order",
            "warrant": {"kind": "coherence", "grounds": ["requirement-shared-meaning"]},
            "warrants": [{"kind": "contrary", "grounds": ["requirement-research-local"]}],
        }
        record = {"id": "proposition-legacy", "type": "Proposition", "name": "Legacy claim",
                  "description": "A claim in the earlier shape.", "status": "planned",
                  "metadata": {"basis": "stated", "authority": RESEARCH, "epistemic": legacy}}
        self.add("Earlier shape stays valid", record)
        plan = self.service.execute("plan_metamodel_migration", target="2.1.0")["data"]["epistemic_migration"]
        # The fixture's own Decisions still use the earlier shape and migrate too.
        self.assertIn("proposition-legacy", plan["records"])
        self.commit(self.propose("Migrate epistemic shape", plan["changes"])["data"]["proposal_id"])
        migrated = self.service.execute("get_record", record_id="proposition-legacy")["data"]["record"]["metadata"]["epistemic"]
        self.assertNotIn("warrant", migrated)
        self.assertNotIn("role", migrated)
        self.assertEqual([(item["kind"], item["grounds"]) for item in migrated["warrants"]],
                         [("coherence", ["requirement-shared-meaning"]), ("contrary", ["requirement-research-local"])])
        self.assertEqual(migrated["roles"], ["source:working hypothesis"])
        self.assertEqual((migrated["statement_type"], migrated["adoption"], migrated["applicability"]),
                         ("hypothesis", "adopted", "created physical order"))
        self.assertEqual(self.service.execute("validate_model")["status"], "ok")
        self.assertEqual(self.service.execute("plan_metamodel_migration", target="2.1.0")["data"]["epistemic_migration"]["records"], [])

    def test_roles_are_meaning_labels_are_not(self):
        claim = _claim("proposition-shared-role", "Shared meaning holds across uses.", "premise", "adopted",
                       [_warrant("coherence", ["requirement-shared-meaning"])], authority=FOUNDATION, roles=["rs:axiom"])
        added = self.add("Foundation claim with a role", claim,
                         extra=[{"op": "add_relationship", "foundation_change": True, "relationship": {
                             "type": "depends_on", "from": "proposition-shared-role", "to": "requirement-shared-meaning",
                             "rationale": "The claim rests on the shared requirement."}},
                                {"op": "add_relationship", "relationship": {
                             "type": "depends_on", "from": "requirement-book-local", "to": "proposition-shared-role",
                             "rationale": "The book consumes the shared claim."}}])
        pinned = added["data"]["legacy_archives"]["after"]
        self.repin("realisation-book", pinned)
        # A consumer label in classification.json does not touch canonical meaning.
        current = self.service.execute("get_classification")["data"]
        document = current["document"]
        document["groups"].append({"id": "book.tone", "namespace": "book", "name": "tone", "labels": ["axiomatic"],
                                   "min": 0, "max": 1, "entity_types": ["Proposition"]})
        document["assignments"].append({"group": "book.tone", "record": "proposition-shared-role", "labels": ["axiomatic"]})
        stored = self.service.execute("put_classification", document=document, expected_classification_revision=current["revision"])
        self.assertEqual(stored["status"], "ok", stored)
        self.assertEqual(self.service.execute("get_record", record_id="foundation-shared")["data"]["foundation_revision"], pinned)
        # A meaning-bearing role is semantic: changing it mints, and the old pin keeps the old role.
        changed = self.commit(self.propose("Role changes meaning", [{
            "op": "update_record", "id": "proposition-shared-role", "foundation_change": True,
            "patch": {"metadata": {"epistemic": {**claim["metadata"]["epistemic"], "roles": ["rs:working-hypothesis"]}}}}])["data"]["proposal_id"])
        self.assertEqual(set(changed["data"]["legacy_archives"]["foundations"]), {"foundation-shared"})
        old = self.service.execute("get_record", record_id="proposition-shared-role", realisation="realisation-book")
        self.assertEqual(old["data"]["record"]["metadata"]["epistemic"]["roles"], ["rs:axiom"])

    # -- #50 / OQ-003: one linkage per endpoint set, directed meanings inside --

    def test_reverse_meanings_share_one_linkage_and_duplicates_merge(self):
        loaded = JsonStorage(self.root).load()
        existing = loaded.by_id["linkage-scripture-narrative"]
        directions = {(item["from"], item["to"]) for item in existing["metadata"]["relations"]}
        self.assertEqual(len(directions), 2, "the fixture pair already holds both directions")
        duplicate = _linkage("linkage-scripture-narrative-copy", ["requirement-research-local", "requirement-book-local"],
                             [_pair("requirement-book-local", "requirement-research-local", "retells")])
        findings = self.rules("Second linkage on the same pair", [{"op": "add_record", "record": duplicate}])
        self.assertIn(("linkage.pair", "linkage-scripture-narrative-copy"), findings)
        self.assertIn(("linkage.pair", "linkage-scripture-narrative"), findings)
        # Out of band (a legacy model), then the explicit migration merges it.
        nodes_path = self.root / "knowledge" / "nodes" / "records.json"
        nodes = json.loads(nodes_path.read_text(encoding="utf-8"))
        nodes.append(duplicate)
        nodes_path.write_text(json.dumps(sorted(nodes, key=lambda item: item["id"]), indent=2) + "\n", encoding="utf-8")
        plan = self.service.execute("plan_metamodel_migration", target="2.1.0")["data"]["linkage_migration"]
        self.assertEqual(plan["merges"], [{"keep": "linkage-scripture-narrative", "retire": ["linkage-scripture-narrative-copy"]}])
        self.commit(self.propose("Merge duplicate linkage", plan["changes"])["data"]["proposal_id"])
        merged = self.service.execute("get_record", record_id="linkage-scripture-narrative")["data"]["record"]
        self.assertEqual(len(merged["metadata"]["relations"]), 3)
        self.assertEqual(self.service.execute("get_record", record_id="linkage-scripture-narrative-copy")["data"]["record"]["status"], "retired")
        self.assertEqual(self.service.execute("validate_model")["status"], "ok")

    def test_same_pair_in_another_context_coexists(self):
        own = _linkage("linkage-book-reading", ["requirement-research-local", "requirement-book-local"],
                       [_pair("requirement-book-local", "requirement-research-local", "retells")], authority=BOOK)
        self.assertNotIn("linkage.pair", {rule for rule, _record in self.rules("Book's own reading", [{"op": "add_record", "record": own}])})

    def test_n_ary_meaning_is_kept_and_pairwise_flattening_is_flagged(self):
        endpoints = ["requirement-book-local", "requirement-research-local", "requirement-worship-local"]
        flattened = _linkage("linkage-flattened", endpoints, [
            _pair("requirement-book-local", "requirement-research-local", "echoes"),
            _pair("requirement-research-local", "requirement-worship-local", "grounds"),
        ])
        self.assertIn(("linkage.reducible", "linkage-flattened"), self.rules("Flattened", [{"op": "add_record", "record": flattened}]))
        two = _linkage("linkage-two-participants", endpoints[:2] + ["requirement-delivery-local"], [{
            "participants": endpoints[:2], "meaning": "A pair dressed as n-ary.", "rationale": "This is really a directed pair relation."}])
        self.assertIn(("linkage.relation", "linkage-two-participants"), self.rules("Two participants", [{"op": "add_record", "record": two}]))
        irreducible = JsonStorage(self.root).load().by_id["linkage-irreducible"]
        self.assertEqual(len(irreducible["metadata"]["relations"][0]["participants"]), 3)
        self.assertEqual(self.service.execute("validate_model")["status"], "ok")

    def test_foundation_linkage_semantics_survive_a_pin(self):
        linkage = _linkage("linkage-shared-pair", ["requirement-shared-meaning", "requirement-book-local"],
                           [_pair("requirement-shared-meaning", "requirement-book-local", "constrains"),
                            _pair("requirement-book-local", "requirement-shared-meaning", "illustrates")],
                           authority=FOUNDATION)
        added = self.add("Foundation linkage", linkage)
        pinned = added["data"]["legacy_archives"]["after"]
        stored = json.loads((self.root / "revisions" / f"{pinned}.json").read_text(encoding="utf-8"))
        self.assertEqual(stored["records"]["linkage-shared-pair"]["metadata"]["relations"], linkage["metadata"]["relations"])
        self.assertEqual(stored["endpoints"]["requirement-book-local"], {"id": "requirement-book-local", "type": "Requirement"})
        self.repin("realisation-book", pinned, "compatible")
        changed = self.commit(self.propose("Change a directed meaning", [{
            "op": "update_record", "id": "linkage-shared-pair", "foundation_change": True,
            "patch": {"metadata": {"relations": [_pair("requirement-shared-meaning", "requirement-book-local", "requires")]}}}])["data"]["proposal_id"])
        self.assertIn("foundation-shared", changed["data"]["legacy_archives"]["foundations"])
        view = context_view(JsonStorage(self.root).load(), "realisation-book")
        self.assertEqual(view["records"]["linkage-shared-pair"]["metadata"]["relations"], linkage["metadata"]["relations"])
        impact = self.service.execute("analyse_impact", record_id="linkage-shared-pair", change_kind="revision")["data"]
        self.assertIn("realisation-book", impact["affected"])


if __name__ == "__main__":
    unittest.main()
