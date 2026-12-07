"""Chronology-first step 2 (#62): one temporal resolver for every scoped read.

Acceptance (requirement-resolved-realisation-context and
requirement-realisation-pins as amended): an ordinary reference needs no pin;
current follows a committed shared change without editing the reference; an
explicit earlier cutoff reconstructs foundation and local meaning from the
same time; different consumers can read at different dates; missing history
is never answered from now; legacy pins are not silently rebased; a source
whose bytes no longer match the selected time leaves the context incomplete.
"""

from __future__ import annotations

import json
import sys
import tempfile
import unittest
from datetime import datetime, timezone
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from coherent_fixture import write_project
from test_service import ROOT  # noqa: F401  (puts src/tooling on the path)

from scl.service import ModelService

UTC = timezone.utc
T = {name: datetime(2026, 12, 7, hour, tzinfo=UTC) for name, hour in
     (("unpin", 9), ("shared", 10), ("local", 11), ("depend", 12), ("move", 13), ("late", 14))}


def at(hour, minute=30):
    return datetime(2026, 12, 7, hour, minute, tzinfo=UTC).strftime("%Y-%m-%dT%H:%M:%SZ")


class Clock:
    def __init__(self):
        self.now = T["unpin"]

    def __call__(self):
        return self.now


def unpin(realisation):
    return [
        {"op": "remove_relationship", "id": f"{realisation}-references-foundation-shared",
         "reason": "Ordinary references need no pin; the read chooses the time."},
        {"op": "add_relationship", "relationship": {
            "type": "references", "from": realisation, "to": "foundation-shared",
            "rationale": "The realisation uses the shared understanding as it evolves."}},
    ]


class TemporalResolverTests(unittest.TestCase):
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
        proposal_id = proposed["data"]["proposal_id"]
        self.service.execute("approve_change", proposal_id=proposal_id, identity="test-reviewer", expected_revision=revision)
        committed = self.service.execute("commit_change", proposal_id=proposal_id, expected_revision=revision)
        self.assertEqual(committed["status"], "ok", committed)
        return committed["data"]

    def read(self, operation, **params):
        return self.service.execute(operation, **params)

    def journey(self):
        """Unpin research and book; then a shared change, a local change, a new dependency, an ownership move."""
        self.change("Use ordinary references", unpin("realisation-research") + unpin("realisation-book"), T["unpin"])
        self.change("Revise shared meaning", [{"op": "update_record", "id": "requirement-shared-meaning", "foundation_change": True,
                                               "patch": {"description": "Shared canonical meaning, second wording."}}], T["shared"])
        self.change("Revise the research note", [{"op": "update_record", "id": "requirement-research-local",
                                                  "patch": {"description": "Research note, revised after the shared change."}}], T["local"])
        self.change("Add a shared term and depend on it", [
            {"op": "add_record", "foundation_change": True, "record": {
                "id": "requirement-shared-term", "type": "Requirement", "name": "Shared term",
                "description": "The shared understanding defines one further term.", "status": "planned",
                "metadata": {"basis": "stated", "authority": {"context": "foundation-shared", "kind": "foundation"},
                             "acceptance": "Given the shared term, each consumer reads one definition."}}},
            {"op": "add_relationship", "foundation_change": True, "relationship": {
                "type": "specifies", "from": "requirement-shared-term", "to": "model-shared",
                "rationale": "The shared term constrains the shared interaction."}},
            {"op": "add_relationship", "relationship": {
                "type": "depends_on", "from": "requirement-research-local", "to": "requirement-shared-term",
                "rationale": "Research now relies on the shared term."}},
        ], T["depend"])
        self.change("Move the worship note to the book", [{"op": "update_record", "id": "requirement-worship-local", "patch": {
            "metadata": {"authority": {"context": "realisation-book", "kind": "realisation"}}}}], T["move"])
        self.clock.now = T["late"]

    def test_current_follows_shared_change_without_editing_the_reference(self):
        self.change("Use ordinary references", unpin("realisation-research"), T["unpin"])
        reference = self.read("get_record", record_id="realisation-research")["data"]
        before = json.loads((self.root / "knowledge/relationships/links.json").read_text())
        edge = next(r for r in before if r["id"] == "realisation-research-references-foundation-shared")
        self.assertNotIn("pin", edge)
        self.change("Revise shared meaning", [{"op": "update_record", "id": "requirement-shared-meaning", "foundation_change": True,
                                               "patch": {"description": "Shared canonical meaning, second wording."}}], T["shared"])
        after = json.loads((self.root / "knowledge/relationships/links.json").read_text())
        self.assertEqual(next(r for r in after if r["id"] == edge["id"]), edge)
        self.assertEqual(self.read("get_record", record_id="realisation-research")["data"], reference)
        current = self.read("get_record", record_id="requirement-shared-meaning", realisation="realisation-research")["data"]
        self.assertEqual(current["record"]["description"], "Shared canonical meaning, second wording.")
        context = current["context"]
        self.assertEqual((context["status"], context["complete"], context["pins"]), ("resolved", True, {}))
        self.assertEqual((context["time"]["mode"], context["time"]["transaction"]), ("current", 2))
        self.assertEqual(set(context["foundations"]), {"foundation-shared"})
        self.assertNotIn("revision", current)

    def test_one_cutoff_resolves_foundation_and_local_meaning_together(self):
        self.journey()
        shared = lambda as_of: self.read("get_record", record_id="requirement-shared-meaning",
                                         realisation="realisation-research", as_of=as_of)["data"]
        local = lambda as_of: self.read("get_record", record_id="requirement-research-local",
                                        realisation="realisation-research", as_of=as_of)["data"]
        early = shared(at(9))
        self.assertNotEqual(early["record"]["description"], "Shared canonical meaning, second wording.")
        self.assertEqual(early["context"]["time"]["transaction"], 1)
        # Between the shared change and the local change: new foundation, old local note.
        self.assertEqual(shared(at(10))["record"]["description"], "Shared canonical meaning, second wording.")
        self.assertNotEqual(local(at(10))["record"]["description"], "Research note, revised after the shared change.")
        self.assertEqual(local(at(11))["record"]["description"], "Research note, revised after the shared change.")
        # Identity differs per cutoff and is stable for the same cutoff.
        self.assertNotEqual(early["context"]["identity"], shared(at(10))["context"]["identity"])
        self.assertEqual(shared(at(10))["context"]["identity"], shared(at(10, 45))["context"]["identity"])
        self.assertEqual(shared(at(10))["context"]["identity"], local(at(10))["context"]["identity"])
        # A commit unrelated to the book (research's local edit at 11:00) leaves the book's identity
        # unchanged; the time still says which transaction was read.
        book = lambda as_of: self.read("get_record", record_id="requirement-shared-meaning",
                                       realisation="realisation-book", as_of=as_of)["data"]["context"]
        self.assertEqual(book(at(10))["identity"], book(at(11))["identity"])
        self.assertEqual((book(at(10))["time"]["transaction"], book(at(11))["time"]["transaction"]), (2, 3))
        # Moving research's worship note to the book at 13:00 changes both contexts.
        self.assertNotEqual(shared(at(12))["context"]["identity"], shared(at(13))["context"]["identity"])
        self.assertNotEqual(book(at(12))["identity"], book(at(13))["identity"])
        latest = shared(at(14))["context"]
        now = self.read("get_record", record_id="requirement-shared-meaning", realisation="realisation-research")["data"]["context"]
        self.assertEqual((latest["identity"], latest["time"]["transaction"]), (now["identity"], now["time"]["transaction"]))

    def test_dependency_closure_follows_the_selected_time(self):
        self.journey()
        before = self.read("get_trace", record_id="requirement-research-local", realisation="realisation-research", as_of=at(11))
        self.assertEqual(before["status"], "ok", before)
        dependants = lambda as_of: self.read("get_dependants", record_id="requirement-shared-term",
                                             realisation="realisation-research", as_of=as_of)
        self.assertEqual(dependants(at(11))["findings"][0]["rule"], "revision.context")
        self.assertEqual(dependants(at(12))["data"]["items"], ["requirement-research-local"])
        found = lambda as_of: self.read("find_records", query="shared term", realisation="realisation-research", as_of=as_of)["data"]
        self.assertEqual(found(at(11))["total"], 0)
        self.assertEqual([item["id"] for item in found(at(12))["items"]], ["requirement-shared-term"])
        self.assertEqual(found(at(12))["context"]["time"]["transaction"], 4)
        # Unscoped as_of uses the same state.
        self.assertEqual(self.read("get_dependants", record_id="requirement-shared-term", as_of=at(11))["findings"][0]["rule"],
                         "history.absent")
        self.assertIn("requirement-research-local",
                      self.read("get_dependants", record_id="requirement-shared-term", as_of=at(12))["data"]["items"])

    def test_ownership_and_authority_follow_the_selected_time(self):
        self.journey()
        book = lambda as_of: self.read("find_records", query="worship", realisation="realisation-book", as_of=as_of)["data"]
        self.assertEqual(book(at(12))["total"], 0)
        self.assertEqual([item["id"] for item in book(at(13))["items"]], ["domain-worship", "requirement-worship-local"])

    def test_consumers_read_at_different_dates_without_changing_references(self):
        self.journey()
        links = (self.root / "knowledge/relationships/links.json").read_bytes()
        research_now = self.read("get_record", record_id="requirement-shared-meaning", realisation="realisation-research")["data"]
        book_then = self.read("get_record", record_id="requirement-shared-meaning", realisation="realisation-book", as_of=at(9))["data"]
        self.assertEqual(research_now["record"]["description"], "Shared canonical meaning, second wording.")
        self.assertNotEqual(book_then["record"]["description"], research_now["record"]["description"])
        self.assertEqual((self.root / "knowledge/relationships/links.json").read_bytes(), links)

    def test_missing_history_and_absent_contexts_are_not_answered_from_now(self):
        self.journey()
        early = self.read("get_record", record_id="requirement-shared-meaning", realisation="realisation-research",
                          as_of="2026-12-07T08:00:00Z")
        self.assertEqual(early["findings"][0]["rule"], "history.unavailable")
        absent = self.read("get_record", record_id="requirement-shared-term", realisation="realisation-research", as_of=at(11))
        self.assertEqual(absent["findings"][0]["rule"], "revision.context")
        self.assertEqual(self.read("get_record", record_id="requirement-shared-term", as_of=at(11))["findings"][0]["rule"],
                         "history.absent")

    def test_legacy_pins_are_not_rebased_and_mixed_references_are_refused(self):
        self.journey()
        # Delivery still has its legacy pin: a dated read is not rebased to the pin or to now.
        dated = self.read("get_trace", record_id="requirement-delivery-local", realisation="realisation-delivery", as_of=at(12))
        self.assertEqual(dated["findings"][0]["rule"], "history.legacy")
        self.change("Second, ordinary reference for delivery", [
            {"op": "add_relationship", "relationship": {
                "type": "references", "from": "realisation-delivery", "to": "foundation-other",
                "rationale": "Delivery also uses a second foundation without a pin."}},
            {"op": "add_record", "foundation_change": True, "record": {
                "id": "foundation-other", "type": "Foundation", "name": "Other understanding",
                "description": "A second shared context.", "status": "planned", "metadata": {"basis": "stated"}}},
        ], T["late"])
        mixed = self.read("get_trace", record_id="requirement-delivery-local", realisation="realisation-delivery")
        self.assertEqual(mixed["findings"][0]["rule"], "history.legacy")
        self.assertIn("mixes legacy pinned references", mixed["findings"][0]["message"])

    def test_source_bytes_must_match_the_selected_time(self):
        self.change("Use ordinary references", unpin("realisation-research"), T["unpin"])
        (self.root / "docs").mkdir(exist_ok=True)
        source = self.root / "docs" / "basis.md"
        source.write_text("# Basis\n\nThe research note rests on this paragraph.\n", encoding="utf-8")
        evidence = "basis:docs/basis.md#Basis"
        changes = [{"op": "declare_source", "source": {"alias": "basis", "path": "docs/basis.md", "ref": "basis-v1"}}]
        for node in json.loads((self.root / "knowledge/nodes/records.json").read_text()):
            if node["type"] in {"Intent", "Outcome", "Model", "Requirement"}:
                change = {"op": "update_record", "id": node["id"], "patch": {"metadata": {"evidence": [evidence]}}}
                if node.get("metadata", {}).get("authority", {}).get("kind") == "foundation":
                    change["foundation_change"] = True
                changes.append(change)
        self.change("Declare and cite the basis", changes, T["shared"])
        self.clock.now = T["late"]
        read = lambda **extra: self.read("get_record", record_id="requirement-research-local",
                                         realisation="realisation-research", **extra)["data"]["context"]
        self.assertEqual((read(as_of=at(10))["sources"], read(as_of=at(10))["complete"]), ({"basis": "verified"}, True))
        self.assertEqual(read()["sources"], {"basis": "current"})
        source.write_text("# Basis\n\nThe paragraph was rewritten later.\n", encoding="utf-8")
        then = read(as_of=at(10))
        self.assertEqual((then["sources"], then["complete"]), ({"basis": "changed"}, False))
        self.assertIn("source:basis", then["unavailable"])
        self.assertEqual(read()["sources"], {"basis": "current"})
        source.unlink()
        self.assertEqual((read()["sources"], read()["complete"]), ({"basis": "unavailable"}, False))

    def classify(self, when):
        """Record one classification that labels the shared term inside the research view."""
        self.clock.now = when
        current = self.read("get_classification")["data"]
        document = json.loads(json.dumps(current["document"]))
        document["groups"].append({"id": "research.status", "namespace": "research", "name": "status",
                                   "entity_types": ["Requirement"], "realisations": ["realisation-research"],
                                   "labels": ["draft", "settled"], "min": 0, "max": 1})
        document["assignments"].append({"group": "research.status", "record": "requirement-shared-term", "labels": ["draft"]})
        put = self.read("put_classification", document=document, expected_classification_revision=current["revision"])
        self.assertEqual(put["status"], "ok", put)
        return put["data"]

    def drop_dependency(self, when):
        self.change("Research no longer relies on the term", [{
            "op": "remove_relationship", "id": "requirement-research-local-depends_on-requirement-shared-term",
            "reason": "The research note no longer uses the shared term."}], when)

    def test_classification_is_judged_with_the_model_and_labels_of_one_time(self):
        self.journey()
        self.classify(datetime(2026, 12, 7, 12, 15, tzinfo=UTC))
        self.drop_dependency(datetime(2026, 12, 7, 15, tzinfo=UTC))
        self.clock.now = datetime(2026, 12, 7, 16, tzinfo=UTC)
        validate = lambda **extra: self.read("validate_classification", **extra)["data"]
        now = validate()
        self.assertEqual(now["validation_status"], "invalid")
        self.assertIn("requirement-shared-term", {f["record_id"] for f in now["findings"]})
        then = validate(as_of=at(12))
        self.assertEqual(then["validation_status"], "valid", then)
        self.assertEqual((then["time"]["transaction"], then["classification_as_of"]["transaction"]), (4, 1))
        # Before the first recorded classification write: unavailable, not today's labels.
        early = self.read("validate_classification", as_of=at(11))
        self.assertEqual(early["findings"][0]["rule"], "history.unavailable")
        recorded = self.read("get_classification", as_of=at(13))["data"]
        self.assertEqual(recorded["as_of"]["transaction"], 1)
        self.assertIn("research.status", {group["id"] for group in recorded["document"]["groups"]})

    def test_classification_edited_outside_the_service_is_not_dated(self):
        self.journey()
        self.classify(datetime(2026, 12, 7, 12, 15, tzinfo=UTC))
        self.clock.now = datetime(2026, 12, 7, 16, tzinfo=UTC)
        path = self.root / self.read("get_classification")["data"]["path"]
        document = json.loads(path.read_text())
        document["assignments"] = [a for a in document["assignments"] if a["group"] != "research.status"]
        path.write_text(json.dumps(document, indent=2) + "\n")
        after = self.read("get_classification", as_of=at(15))
        self.assertEqual(after["findings"][0]["rule"], "history.unavailable")
        self.assertIn("outside the service", after["findings"][0]["message"])

    def declare_basis(self, when):
        """Declare one source and cite it from every chain record (evidence becomes mandatory)."""
        (self.root / "docs").mkdir(exist_ok=True)
        source = self.root / "docs" / "basis.md"
        source.write_text("# Basis\n\nThe research note rests on this paragraph.\n", encoding="utf-8")
        changes = [{"op": "declare_source", "source": {"alias": "basis", "path": "docs/basis.md", "ref": "basis-v1"}}]
        for node in json.loads((self.root / "knowledge/nodes/records.json").read_text()):
            if node["type"] in {"Intent", "Outcome", "Model", "Requirement"}:
                change = {"op": "update_record", "id": node["id"], "patch": {"metadata": {"evidence": ["basis:docs/basis.md#Basis"]}}}
                if node.get("metadata", {}).get("authority", {}).get("kind") == "foundation":
                    change["foundation_change"] = True
                changes.append(change)
        self.change("Declare and cite the basis", changes, when)
        return source

    def test_a_hand_edit_between_recorded_classification_writes_is_not_hidden(self):
        self.journey()
        self.classify(datetime(2026, 12, 7, 12, 15, tzinfo=UTC))
        path = self.root / self.read("get_classification")["data"]["path"]
        document = json.loads(path.read_text())
        document["assignments"] = [a for a in document["assignments"] if a["group"] != "research.status"]
        path.write_text(json.dumps(document, indent=2) + "\n")  # outside the service, time unknown
        self.clock.now = datetime(2026, 12, 7, 15, tzinfo=UTC)
        current = self.read("get_classification")["data"]
        self.assertEqual(self.read("put_classification", document=current["document"],
                                   expected_classification_revision=current["revision"])["status"], "ok")
        self.clock.now = datetime(2026, 12, 7, 16, tzinfo=UTC)
        between = self.read("get_classification", as_of=at(13))
        self.assertEqual(between["findings"][0]["rule"], "history.unavailable")
        self.assertIn("between recorded writes 1 and 2", between["findings"][0]["message"])
        self.assertEqual(self.read("get_classification", as_of=at(15))["data"]["as_of"]["transaction"], 2)

    def test_incomplete_contexts_cannot_certify_classification(self):
        self.change("Use ordinary references", unpin("realisation-research"), T["unpin"])
        source = self.declare_basis(T["shared"])
        self.clock.now = datetime(2026, 12, 7, 10, 15, tzinfo=UTC)
        current = self.read("get_classification")["data"]
        document = json.loads(json.dumps(current["document"]))
        document["groups"].append({"id": "research.status", "namespace": "research", "name": "status",
                                   "entity_types": ["Requirement"], "realisations": ["realisation-research"],
                                   "labels": ["draft", "settled"], "min": 0, "max": 1})
        document["assignments"].append({"group": "research.status", "record": "requirement-shared-meaning", "labels": ["draft"]})
        self.assertEqual(self.read("put_classification", document=document,
                                   expected_classification_revision=current["revision"])["status"], "ok")
        self.clock.now = T["late"]
        self.assertEqual(self.read("validate_classification", as_of=at(10))["data"]["validation_status"], "valid")
        source.write_text("# Basis\n\nRewritten later.\n", encoding="utf-8")
        refused = self.read("validate_classification", as_of=at(10))["data"]
        self.assertEqual(refused["validation_status"], "invalid")
        self.assertIn(("classification.context", "requirement-shared-meaning"),
                      {(f["rule"], f["record_id"]) for f in refused["findings"]})

    def test_validation_of_a_context_refuses_an_incomplete_one(self):
        self.change("Use ordinary references", unpin("realisation-research"), T["unpin"])
        source = self.declare_basis(T["shared"])
        self.clock.now = T["late"]
        valid = self.read("validate_model", realisation="realisation-research", as_of=at(10))
        self.assertEqual(valid["data"]["validation_status"], "valid", valid)
        self.assertTrue(valid["data"]["context"]["complete"])
        source.write_text("# Basis\n\nRewritten.\n", encoding="utf-8")
        refused = self.read("validate_model", realisation="realisation-research", as_of=at(10))
        self.assertEqual(refused["findings"][0]["rule"], "context.incomplete", refused)
        self.assertIn("source:basis", refused["findings"][0]["message"])
        whole = self.read("validate_model", as_of=at(10))["data"]
        self.assertEqual((whole["validation_status"], whole["not_checked"]), ("partial", ["metamodel files", "question register file"]))

    def test_impact_follows_current_consumers_at_the_selected_time(self):
        self.journey()
        impact = lambda record, **extra: self.read("analyse_impact", record_id=record, change_kind="revision", **extra)
        term = impact("requirement-shared-term")["data"]
        self.assertIn("realisation-research", term["affected"])
        self.assertNotIn("realisation-book", term["affected"])
        self.assertFalse([u for u in term["uncertainty"] if "no exact or compatible marker" in u])
        self.assertEqual(impact("requirement-shared-term", as_of=at(11))["findings"][0]["rule"], "history.absent")
        meaning = impact("requirement-shared-meaning", as_of=at(10))["data"]
        self.assertTrue({"realisation-research", "realisation-book"} <= set(meaning["affected"]), meaning)
        self.assertEqual(meaning["time"]["transaction"], 2)
        scoped = impact("requirement-shared-meaning", realisation="realisation-book", as_of=at(10))["data"]
        self.assertNotIn("realisation-research", scoped["affected"])
        self.assertIn("realisation-book", scoped["affected"])
        self.assertTrue(scoped["context"]["complete"])
        self.assertFalse(scoped["pins_rewritten"])

    def test_diff_reports_what_changed_between_two_times(self):
        self.journey()
        whole = self.read("diff_history", from_as_of=at(10), to_as_of=at(12))["data"]
        self.assertEqual((whole["from"]["transaction"], whole["to"]["transaction"]), (2, 4))
        found = {(c["kind"], c["id"], c["change"]) for c in whole["changes"]["items"]}
        self.assertIn(("records", "requirement-research-local", "changed"), found)
        self.assertIn(("records", "requirement-shared-term", "added"), found)
        self.assertIn(("relationships", "requirement-research-local-depends_on-requirement-shared-term", "added"), found)
        self.assertNotIn(("records", "requirement-shared-meaning", "changed"), found)
        one = self.read("diff_history", from_as_of=at(9), id="requirement-shared-meaning")["data"]
        [change] = one["changes"]["items"]
        self.assertEqual(change["after"]["description"], "Shared canonical meaning, second wording.")
        self.assertNotEqual(change["before"]["description"], change["after"]["description"])
        self.assertEqual(one["to"]["mode"], "current")
        # Within the book's context the research note's revision is not visible.
        book = self.read("diff_history", from_as_of=at(10), to_as_of=at(13), realisation="realisation-book")["data"]
        ids = {c["id"] for c in book["changes"]["items"]}
        self.assertNotIn("requirement-research-local", ids)
        self.assertIn("requirement-worship-local", ids)
        self.assertEqual((book["from_context"]["time"]["transaction"], book["to_context"]["time"]["transaction"]), (2, 5))
        self.assertEqual(self.read("diff_history", from_as_of=at(12), to_as_of=at(10))["findings"][0]["rule"], "history.cutoff")
        self.assertEqual(self.read("diff_history", from_as_of="2026-12-07T08:00:00Z")["findings"][0]["rule"], "history.unavailable")

    def test_closure_follows_warrants_and_contained_linkages(self):
        self.journey()
        book = lambda **extra: self.read("get_record", record_id="decision-compatibility-only",
                                         realisation="realisation-book", **extra)["data"]["context"]
        warrant = lambda grounds: {"op": "update_record", "id": "decision-compatibility-only", "patch": {"metadata": {"epistemic": {
            "statement_type": "inference", "adoption": "undetermined", "warrants": [{
                "kind": "compatibility", "grounds": grounds,
                "rationale": "Compatibility with the cited record; this does not adopt the claim."}]}}}}
        # A warrant ground is a semantic dependency: the shared term joins the book's context.
        self.change("Ground the book's claim in the shared term", [warrant(["requirement-shared-term"])], datetime(2026, 12, 7, 14, 10, tzinfo=UTC))
        self.clock.now = datetime(2026, 12, 7, 14, 20, tzinfo=UTC)
        found = self.read("find_records", query="shared term", realisation="realisation-book")["data"]
        self.assertEqual([item["id"] for item in found["items"]], ["requirement-shared-term"])
        self.assertTrue(book()["complete"])
        # A ground the book's context cannot supply (research's own note) makes it incomplete.
        self.change("Ground it in research's note", [warrant(["requirement-research-local"])], datetime(2026, 12, 7, 14, 30, tzinfo=UTC))
        self.clock.now = datetime(2026, 12, 7, 14, 40, tzinfo=UTC)
        incomplete = book()
        self.assertEqual((incomplete["complete"], incomplete["unavailable"]), (False, ["requirement-research-local"]))
        self.assertEqual(self.read("validate_model", realisation="realisation-book")["findings"][0]["rule"], "context.incomplete")
        # Earlier, by date, the context was complete and held the shared term.
        self.assertTrue(book(as_of=at(14, 20))["complete"])
        # A linkage among records the book holds joins it; one reaching outside does not.
        self.change("Link the book note to the shared meaning", [
            warrant(["requirement-shared-term"]),
            {"op": "add_record", "record": {
                "id": "linkage-book-shared", "type": "Linkage", "name": "Book note and shared meaning",
                "description": "The book note illustrates the shared meaning.", "status": "planned",
                "metadata": {"basis": "stated", "endpoints": ["requirement-book-local", "requirement-shared-meaning"],
                             "relations": [{"from": "requirement-book-local", "to": "requirement-shared-meaning",
                                            "meaning": "illustrates",
                                            "rationale": "The book note gives a reader an example of the shared meaning."}]}}},
        ], datetime(2026, 12, 7, 14, 50, tzinfo=UTC))
        self.clock.now = datetime(2026, 12, 7, 15, 0, tzinfo=UTC)
        in_book = self.read("find_records", query="book note and shared", realisation="realisation-book")["data"]
        self.assertEqual([item["id"] for item in in_book["items"]], ["linkage-book-shared"])
        self.assertEqual(self.read("find_records", query="book note and shared", realisation="realisation-research")["data"]["total"], 0)
        self.assertNotIn("linkage-scripture-narrative",
                         {i["id"] for i in self.read("find_records", query="", realisation="realisation-book", limit=100)["data"]["items"]})
        before = book()["identity"]
        self.change("Reword the linkage", [{"op": "update_record", "id": "linkage-book-shared", "patch": {"metadata": {"relations": [{
            "from": "requirement-book-local", "to": "requirement-shared-meaning", "meaning": "illustrates",
            "rationale": "The book note gives a reader a worked example of the shared meaning."}]}}}], datetime(2026, 12, 7, 15, 10, tzinfo=UTC))
        self.clock.now = datetime(2026, 12, 7, 15, 20, tzinfo=UTC)
        self.assertNotEqual(book()["identity"], before)
        changed = self.read("diff_history", from_as_of=at(15, 0), realisation="realisation-book")["data"]["changes"]["items"]
        self.assertEqual([(c["id"], c["change"]) for c in changed], [("linkage-book-shared", "changed")])

        self.change("A dependency of the joined linkage", [{"op": "add_relationship", "relationship": {
            "type": "depends_on", "from": "linkage-book-shared", "to": "intent-shared",
            "rationale": "Interpreting the example uses the shared purpose."}}],
                    datetime(2026, 12, 7, 15, 30, tzinfo=UTC))
        self.clock.now = datetime(2026, 12, 7, 15, 40, tzinfo=UTC)
        resolved = self.read("get_record", record_id="intent-shared", realisation="realisation-book")
        self.assertEqual(resolved["status"], "ok", resolved)

    def test_context_identity_tracks_consumed_foundation_records_and_source_bytes(self):
        self.change("Use ordinary references", unpin("realisation-research"), T["unpin"])
        source = self.declare_basis(T["shared"])
        def context():
            return self.read("get_record", record_id="requirement-research-local",
                             realisation="realisation-research")["data"]["context"]

        before = context()
        self.change("Edit another foundation record", [{"op": "update_record", "id": "intent-shared",
                                                        "foundation_change": True,
                                                        "patch": {"description": "Only another consumer needs this meaning."}}],
                    datetime(2026, 12, 7, 11, tzinfo=UTC))
        self.assertEqual(context()["identity"], before["identity"])
        source.write_text("# Basis\n\nA different basis for the same claim.\n", encoding="utf-8")
        self.assertNotEqual(context()["identity"], before["identity"])

    def test_dated_validation_checks_evidence_against_the_bytes_of_that_time(self):
        self.change("Use ordinary references", unpin("realisation-research"), T["unpin"])
        source = self.declare_basis(T["shared"])
        self.clock.now = T["late"]
        source.write_text("# Rewritten\n\nThe heading the evidence cites is gone.\n", encoding="utf-8")
        # Today the anchor is missing, so current validation fails.
        self.assertEqual(self.read("validate_model")["findings"][0]["rule"], "ref.evidence")
        # As of 10:30 the cited bytes are not available (no git): not rejected, not certified.
        dated = self.read("validate_model", as_of=at(10))
        self.assertEqual(dated["status"], "ok", dated)
        self.assertEqual(set(dated["data"]["not_checked_sources"]), {"basis"})
        self.assertFalse(dated["data"]["complete"])
        scoped = self.read("validate_model", scope="domain:domain-scripture", as_of=at(10))
        self.assertEqual(scoped["data"]["validation_status"], "partial", scoped)

    def test_dated_validation_uses_bytes_from_an_explicit_git_ref(self):
        import shutil
        import subprocess
        if shutil.which("git") is None:
            self.skipTest("git is not installed")
        git = lambda *args: subprocess.run(["git", "-C", str(self.root), *args], capture_output=True, text=True, check=True).stdout.strip()
        (self.root / "docs").mkdir(exist_ok=True)
        source = self.root / "docs" / "basis.md"
        source.write_text("# Basis\n\nThe research note rests on this paragraph.\n", encoding="utf-8")
        git("init", "-q")
        git("-c", "user.name=t", "-c", "user.email=t@example.invalid", "add", "docs/basis.md")
        git("-c", "user.name=t", "-c", "user.email=t@example.invalid", "commit", "-q", "-m", "basis")
        ref = git("rev-parse", "HEAD")
        changes = [{"op": "declare_source", "source": {"alias": "basis", "path": "docs/basis.md", "ref": ref}}]
        for node in json.loads((self.root / "knowledge/nodes/records.json").read_text()):
            if node["type"] in {"Intent", "Outcome", "Model", "Requirement"}:
                change = {"op": "update_record", "id": node["id"], "patch": {"metadata": {"evidence": ["basis:docs/basis.md#Basis"]}}}
                if node.get("metadata", {}).get("authority", {}).get("kind") == "foundation":
                    change["foundation_change"] = True
                changes.append(change)
        self.change("Declare a git-hosted basis", changes, T["shared"])
        self.clock.now = T["late"]
        source.write_text("# Rewritten\n\nGone.\n", encoding="utf-8")
        dated = self.read("validate_model", as_of=at(10))
        self.assertEqual(dated["status"], "ok", dated)
        self.assertNotIn("not_checked_sources", dated["data"])
        from base64 import b64decode
        from scl.baseline import verify_export

        exported = self.read("export_model", as_of=at(10), include_sources=True)["data"]
        self.assertEqual(b64decode(exported["sources"][0]["content_base64"]),
                         b"# Basis\n\nThe research note rests on this paragraph.\n")
        self.assertTrue(verify_export(exported)["verified"], verify_export(exported))

    def test_scoped_validation_keeps_relationship_findings_inside_the_context(self):
        self.journey()
        links_path = self.root / "knowledge/relationships/links.json"
        links = json.loads(links_path.read_text())
        for link in links:
            if link["id"] in ("requirement-research-local-depends_on-requirement-shared-term",
                              "requirement-book-local-depends_on-requirement-shared-meaning"):
                link["rationale"] = "too short"
        links_path.write_text(json.dumps(links, indent=2) + "\n")
        research = self.read("validate_model", realisation="realisation-research")
        found = {(f["rule"], f["record_id"]) for f in research["findings"]}
        self.assertIn(("rel.rationale", "requirement-research-local-depends_on-requirement-shared-term"), found)
        self.assertNotIn(("rel.rationale", "requirement-book-local-depends_on-requirement-shared-meaning"), found)

    def test_scoped_impact_refuses_outside_targets_and_scopes_domains(self):
        self.journey()
        outside = self.read("analyse_impact", record_id="requirement-research-local", change_kind="internal",
                            realisation="realisation-book")
        self.assertEqual(outside["findings"][0]["rule"], "revision.context")
        scoped = self.read("analyse_impact", record_id="requirement-shared-meaning", change_kind="revision",
                           realisation="realisation-book")["data"]
        self.assertEqual(scoped["scope_domains"], ["domain-narrative", "domain-worship"])
        for key in ("affected_domains", "unaffected_domains", "unknown_domains"):
            self.assertTrue(set(scoped[key]) <= set(scoped["scope_domains"]), (key, scoped[key]))
        self.assertNotIn("domain-scripture", scoped["affected_domains"] + scoped["unaffected_domains"] + scoped["unknown_domains"])

    def test_scoped_reads_do_not_write(self):
        self.journey()
        snapshot = {p: p.read_bytes() for p in self.root.rglob("*") if p.is_file() and not p.name == "lock"}
        for as_of in (None, at(10), at(12)):
            extra = {} if as_of is None else {"as_of": as_of}
            self.read("get_record", record_id="requirement-research-local", realisation="realisation-research", **extra)
            self.read("find_records", query="note", realisation="realisation-book", **extra)
            self.read("get_trace", record_id="requirement-research-local", realisation="realisation-research", **extra)
            self.read("get_dependants", record_id="requirement-shared-meaning", realisation="realisation-research", **extra)
            self.read("validate_model", realisation="realisation-research", **extra)
            self.read("diff_history", from_as_of=at(10), realisation="realisation-research")
            self.read("analyse_impact", record_id="requirement-shared-meaning", change_kind="revision", **extra)
        self.assertEqual({p: p.read_bytes() for p in self.root.rglob("*") if p.is_file() and not p.name == "lock"}, snapshot)


if __name__ == "__main__":
    unittest.main()
