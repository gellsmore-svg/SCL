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
        self.assertEqual([item["id"] for item in book(at(13))["items"]], ["requirement-worship-local"])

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

    def test_scoped_reads_do_not_write(self):
        self.journey()
        snapshot = {p: p.read_bytes() for p in self.root.rglob("*") if p.is_file() and not p.name == "lock"}
        for as_of in (None, at(10), at(12)):
            extra = {} if as_of is None else {"as_of": as_of}
            self.read("get_record", record_id="requirement-research-local", realisation="realisation-research", **extra)
            self.read("find_records", query="note", realisation="realisation-book", **extra)
            self.read("get_trace", record_id="requirement-research-local", realisation="realisation-research", **extra)
            self.read("get_dependants", record_id="requirement-shared-meaning", realisation="realisation-research", **extra)
        self.assertEqual({p: p.read_bytes() for p in self.root.rglob("*") if p.is_file() and not p.name == "lock"}, snapshot)


if __name__ == "__main__":
    unittest.main()
