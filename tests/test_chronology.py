"""Chronology-first step 1 (#62): recorded journey, as-of reads, no Git, no baselines.

Acceptance (requirement-recoverable-semantic-chronology): on a no-Git project
with edits, relationship removal, retirement, warrant and ownership changes,
restart and reconstruct current and every earlier cutoff from retained
history. Tied times have one atomic order; the date boundary and timezone are
explicit; a later correction does not backdate earlier knowledge; unrecorded
history is diagnosed; no full-model copy per change.
"""

from __future__ import annotations

import json
import subprocess
import sys
import tempfile
import time
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent))
from coherent_fixture import write_project
from test_service import ROOT

sys.path.insert(0, str(ROOT / "src" / "tooling"))
from scl.chronology import Journal, parse_cutoff, reconstruct, semantic_state
from scl.service import ModelService
from scl.storage import JsonStorage

UTC = timezone.utc


class Clock:
    def __init__(self, start):
        self.now = start

    def __call__(self):
        return self.now


class ChronologyTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name) / "project"
        write_project(self.root)
        self.clock = Clock(datetime(2026, 12, 7, 9, 0, tzinfo=UTC))
        self.service = ModelService(self.root, clock=self.clock)

    def tearDown(self):
        self.tmp.cleanup()

    def restart(self):
        self.service = ModelService(self.root, clock=self.clock)

    def change(self, title, changes, at=None):
        if at is not None:
            self.clock.now = at
        revision = self.service.execute("get_model_revision")["model_revision"]
        proposed = self.service.execute("propose_change", title=title, changes=changes, expected_revision=revision,
                                        origin="human-authored", author="test")
        self.assertEqual(proposed["data"]["validation_status"], "valid", proposed)
        proposal_id = proposed["data"]["proposal_id"]
        approved = self.service.execute("approve_change", proposal_id=proposal_id, identity="test-reviewer", expected_revision=revision)
        self.assertEqual(approved["status"], "ok", approved)
        committed = self.service.execute("commit_change", proposal_id=proposal_id, expected_revision=revision)
        self.assertEqual(committed["status"], "ok", committed)
        return committed["data"]

    def record(self, record_id, as_of=None, **extra):
        params = {"record_id": record_id, **extra}
        if as_of is not None:
            params["as_of"] = as_of
        return self.service.execute("get_record", **params)

    def state_at(self, as_of, zone="UTC"):
        storage = JsonStorage(self.root)
        return reconstruct(semantic_state(storage.load()), Journal(storage).entries(), parse_cutoff(as_of, zone), self.clock())

    def test_journey_reconstructs_every_cutoff_after_restart(self):
        self.assertFalse((self.root / ".git").exists())
        before = self.record("requirement-research-local")["data"]["record"]
        t = [datetime(2026, 12, 7, 10 + hour, 0, tzinfo=UTC) for hour in range(5)]
        self.change("Edit meaning", [{"op": "update_record", "id": "requirement-research-local",
                                      "patch": {"description": "Research note, first revision of its meaning."}}], t[0])
        self.change("Move ownership", [
            {"op": "remove_relationship", "id": "requirement-research-local-owned_by-domain-scripture",
             "reason": "Research note now belongs to narrative."},
            {"op": "add_relationship", "relationship": {"type": "owned_by", "from": "requirement-research-local",
                                                        "to": "domain-narrative",
                                                        "rationale": "The research note is now narrative work."}},
        ], t[1])
        self.change("Change warrant", [{"op": "update_record", "id": "decision-adopted-hypothesis", "patch": {
            "metadata": {"epistemic": {"statement_type": "hypothesis", "adoption": "rejected", "warrants": [{
                "kind": "contrary", "grounds": ["requirement-shared-meaning"],
                "rationale": "The shared meaning now counts against the working hypothesis."}]}}}}], t[2])
        self.change("Add successor", [{"op": "add_record", "record": {
            "id": "decision-revised-hypothesis", "type": "Decision", "name": "Revised hypothesis",
            "description": "The revised hypothesis replaces the earlier working hypothesis.", "status": "planned",
            "metadata": {"basis": "stated"}}},
            {"op": "add_relationship", "relationship": {"type": "constrains", "from": "decision-revised-hypothesis",
                                                        "to": "model-research",
                                                        "rationale": "The revised hypothesis constrains research."}}], t[3])
        self.change("Retire the original", [{"op": "retire_record", "id": "decision-adopted-hypothesis",
                                             "superseded_by": "decision-revised-hypothesis",
                                             "reason": "Superseded by the revised hypothesis."}], t[4])
        self.restart()

        history = self.service.execute("get_history")["data"]
        self.assertTrue(history["verified"], history)
        self.assertEqual(history["transactions"], 5)
        self.assertEqual([e["seq"] for e in history["entries"]["items"]], [5, 4, 3, 2, 1])
        self.assertEqual(history["begins"], "2026-12-07T10:00:00.000000Z")

        # Before recorded chronology: explicit, never the current record.
        early = self.record("requirement-research-local", as_of="2026-12-07T09:59:59Z")
        self.assertEqual(early["status"], "error")
        self.assertEqual(early["findings"][0]["rule"], "history.unavailable")
        self.assertNotIn("data", {k: v for k, v in early.items() if v})

        # Each cutoff recovers what was recorded then.
        first = self.record("requirement-research-local", as_of="2026-12-07T10:30:00Z")["data"]
        self.assertEqual(first["record"]["description"], "Research note, first revision of its meaning.")
        self.assertEqual(first["as_of"]["transaction"], 1)
        self.assertNotEqual(first["record"], before)
        owned = lambda state: sorted(r["to"] for r in state["relationships"].values()
                                     if r["type"] == "owned_by" and r["from"] == "requirement-research-local")
        self.assertEqual(owned(self.state_at("2026-12-07T10:30:00Z")["state"]), ["domain-scripture"])
        self.assertEqual(owned(self.state_at("2026-12-07T11:30:00Z")["state"]), ["domain-narrative"])
        adoption = lambda as_of: self.record("decision-adopted-hypothesis", as_of=as_of)["data"]["record"]["metadata"]["epistemic"]["adoption"]
        self.assertEqual(adoption("2026-12-07T11:30:00Z"), "adopted")
        self.assertEqual(adoption("2026-12-07T12:30:00Z"), "rejected")
        self.assertEqual(self.record("decision-revised-hypothesis", as_of="2026-12-07T12:30:00Z")["findings"][0]["rule"], "history.absent")
        self.assertEqual(self.record("decision-revised-hypothesis", as_of="2026-12-07T13:30:00Z")["status"], "ok")
        retired = lambda as_of: self.record("decision-adopted-hypothesis", as_of=as_of)["data"]["record"]["status"]
        self.assertNotEqual(retired("2026-12-07T13:30:00Z"), "retired")
        self.assertEqual(retired("2026-12-07T14:30:00Z"), "retired")

        # The latest cutoff equals the current model; search uses the same state.
        self.assertEqual(self.state_at("2026-12-07T15:00:00Z")["state"], semantic_state(JsonStorage(self.root).load()))
        found = self.service.execute("find_records", query="revised hypothesis", as_of="2026-12-07T12:30:00Z")["data"]
        self.assertEqual(found["total"], 0)
        self.assertEqual(found["as_of"]["transaction"], 3)
        self.assertEqual(self.service.execute("find_records", query="revised hypothesis")["data"]["total"], 1)

        # History for one identity.
        mine = self.service.execute("get_history", id="decision-adopted-hypothesis")["data"]["entries"]["items"]
        self.assertEqual([e["seq"] for e in mine], [5, 3])
        self.assertEqual(mine[0]["reviewer"], "test-reviewer")

    def test_tied_times_have_one_order_and_the_clock_never_reorders(self):
        moment = datetime(2026, 12, 7, 12, 0, tzinfo=UTC)
        one = self.change("First at noon", [{"op": "update_record", "id": "requirement-book-local",
                                             "patch": {"description": "Book note, noon edit one."}}], moment)
        two = self.change("Second at noon", [{"op": "update_record", "id": "requirement-book-local",
                                              "patch": {"description": "Book note, noon edit two."}}], moment)
        self.assertEqual((one["transaction"]["seq"], two["transaction"]["seq"]), (1, 2))
        self.assertEqual(one["transaction"]["recorded_at"], two["transaction"]["recorded_at"])
        resolved = self.record("requirement-book-local", as_of="2026-12-07T12:00:00Z")["data"]
        self.assertEqual(resolved["record"]["description"], "Book note, noon edit two.")
        self.assertEqual(resolved["as_of"]["transaction"], 2)

        # A clock that goes back is held at the last recorded time, and says so.
        three = self.change("Clock went back", [{"op": "update_record", "id": "requirement-book-local",
                                                 "patch": {"description": "Book note, after a clock step back."}}],
                            moment - timedelta(hours=2))
        self.assertEqual(three["transaction"]["recorded_at"], "2026-12-07T12:00:00.000000Z")
        entry = self.service.execute("get_history", limit=1)["data"]["entries"]["items"][0]
        self.assertTrue(entry["clock_held"])

    def test_date_only_boundary_is_the_end_of_the_local_date(self):
        self.change("Early on the 7th UTC", [{"op": "update_record", "id": "requirement-book-local",
                                              "patch": {"description": "Book note written early on 7 December."}}],
                    datetime(2026, 12, 7, 1, 0, tzinfo=UTC))
        self.change("Late on the 7th UTC", [{"op": "update_record", "id": "requirement-book-local",
                                             "patch": {"description": "Book note written late on 7 December."}}],
                    datetime(2026, 12, 7, 23, 30, tzinfo=UTC))
        self.clock.now = datetime(2026, 12, 9, tzinfo=UTC)
        utc = self.record("requirement-book-local", as_of="2026-12-07")["data"]
        self.assertEqual(utc["record"]["description"], "Book note written late on 7 December.")
        self.assertEqual(utc["as_of"]["bound"], "2026-12-07T23:59:59.999999Z")
        self.assertEqual((utc["as_of"]["kind"], utc["as_of"]["timezone"], utc["as_of"]["stable"]), ("date", "UTC", True))
        # 7 December in Auckland (UTC+13) ends at 10:59:59.999999 UTC.
        nz = self.record("requirement-book-local", as_of="2026-12-07", timezone="Pacific/Auckland")["data"]
        self.assertEqual(nz["record"]["description"], "Book note written early on 7 December.")
        self.assertEqual(nz["as_of"]["bound"], "2026-12-07T10:59:59.999999Z")
        # A naive time uses the named zone; an explicit offset needs none.
        naive = parse_cutoff("2026-12-07T12:00", "Pacific/Auckland")
        self.assertEqual(naive["bound"], datetime(2026, 12, 6, 23, tzinfo=UTC))
        early = self.record("requirement-book-local", as_of="2026-12-07T12:00", timezone="Pacific/Auckland")
        self.assertEqual(early["findings"][0]["rule"], "history.unavailable")
        offset = self.record("requirement-book-local", as_of="2026-12-08T00:00:00+13:00")["data"]["as_of"]
        self.assertIsNone(offset["timezone"])
        # A cutoff that is still in the future is reported as not yet stable.
        self.clock.now = datetime(2026, 12, 7, 23, 45, tzinfo=UTC)
        self.assertFalse(self.record("requirement-book-local", as_of="2026-12-07")["data"]["as_of"]["stable"])
        for bad in ("7 Dec", "2026-13-01", ""):
            self.assertEqual(self.record("requirement-book-local", as_of=bad)["findings"][0]["rule"], "history.cutoff", bad)
        self.assertEqual(self.record("requirement-book-local", as_of="2026-12-07", timezone="Mars/Base")["findings"][0]["rule"],
                         "history.cutoff")

    def test_a_later_correction_does_not_backdate_earlier_knowledge(self):
        self.change("Mistaken claim", [{"op": "update_record", "id": "requirement-research-local",
                                        "patch": {"description": "Research note with a mistaken figure of 12."}}],
                    datetime(2026, 12, 1, 9, tzinfo=UTC))
        self.change("Correction", [{"op": "update_record", "id": "requirement-research-local",
                                    "patch": {"description": "Research note with the corrected figure of 21."}}],
                    datetime(2026, 12, 5, 9, tzinfo=UTC))
        self.clock.now = datetime(2026, 12, 6, tzinfo=UTC)
        self.assertIn("12", self.record("requirement-research-local", as_of="2026-12-03")["data"]["record"]["description"])
        self.assertIn("21", self.record("requirement-research-local")["data"]["record"]["description"])
        correction = self.service.execute("get_history", id="requirement-research-local")["data"]["entries"]["items"][0]
        self.assertEqual(correction["recorded_at"], "2026-12-05T09:00:00.000000Z")

    def test_operational_fields_and_audit_survive_in_history(self):
        self.change("Operational order only", [{"op": "update_record", "id": "requirement-book-local",
                                                "patch": {"metadata": {"order": 7}}}], datetime(2026, 12, 7, 10, tzinfo=UTC))
        self.change("Operational order again", [{"op": "update_record", "id": "requirement-book-local",
                                                 "patch": {"metadata": {"order": 8}}}], datetime(2026, 12, 7, 11, tzinfo=UTC))
        self.clock.now = datetime(2026, 12, 8, tzinfo=UTC)
        old = self.record("requirement-book-local", as_of="2026-12-07T10:30:00Z")["data"]["record"]
        self.assertEqual(old["metadata"]["order"], 7)
        entry = Journal(JsonStorage(self.root)).entries()[1]
        undo = entry["changes"][0]["undo"]
        self.assertEqual(undo["keys"]["metadata"]["keys"]["order"], {"=": 7})
        self.assertEqual(undo["keys"]["metadata"]["keys"]["provenance"], {"=": old["metadata"]["provenance"]})
        history = self.service.execute("get_history", id="requirement-book-local")["data"]["entries"]
        self.assertEqual([len(row["authoring"]) for row in history["items"]], [1, 1])
        current = self.record("requirement-book-local")["data"]["record"]
        self.assertEqual(current["metadata"]["provenance"], history["items"][0]["authoring"])
        for key in ("proposal_id", "title", "origin", "author", "reviewer", "base_revision", "committed_revision", "interpretation"):
            self.assertTrue(entry.get(key), key)
        self.assertEqual(entry["interpretation"]["version"], "2.1.0")

    def test_compaction_preserves_legacy_reverse_deltas_and_receipts(self):
        from unittest.mock import patch
        from scl.domain import _provenance
        from scl.governance import verify_transition
        import shutil

        rid = "requirement-book-local"
        def old_writer(record, proposal, reviewer, original, authoring):
            _provenance(record, proposal, reviewer, original, None)

        def edit(order):
            return self.change(f"Order {order}", [{"op": "update_record", "id": rid,
                                                   "patch": {"metadata": {"order": order}}}],
                               datetime(2026, 12, 7, order, tzinfo=UTC))

        with patch("scl.domain._provenance", old_writer):
            edit(10)
            edit(11)
        before = self.record(rid, as_of="2026-12-07T11:00:00Z")["data"]["record"]
        self.assertEqual(len(before["metadata"]["provenance"]), 2)
        base = Path(self.tmp.name) / "base"
        shutil.copytree(self.root, base)
        edit(12)
        self.restart()
        self.assertEqual(verify_transition(base, self.root, self.service.approval), [])
        self.assertEqual(self.record(rid, as_of="2026-12-07T11:00:00Z")["data"]["record"], before)
        events = self.service.execute("get_history", id=rid)["data"]["entries"]["items"]
        self.assertEqual([len(entry["authoring"]) for entry in events], [1, 1, 1])
        self.assertEqual([entry["authoring"][0] for entry in reversed(events[1:])], before["metadata"]["provenance"])
        self.assertEqual(len(self.record(rid)["data"]["record"]["metadata"]["provenance"]), 1)

        # Once this transition is the base, a history-only PR cannot change any entry.
        shutil.copytree(self.root, base, dirs_exist_ok=True)
        segment = Journal(JsonStorage(self.root)).segments()[0]
        original = segment.read_text().splitlines()
        segment.write_text("\n".join(original[:-1]) + "\n")
        self.assertEqual(verify_transition(base, self.root, self.service.approval)[0].rule, "governance.history")
        entries = list(map(json.loads, original))
        entries[-1]["reviewer"] = "forged-reviewer"
        segment.write_text("\n".join(map(json.dumps, entries)) + "\n")
        self.assertEqual(verify_transition(base, self.root, self.service.approval)[0].rule, "governance.history")

    def test_trusted_boundary_refuses_history_added_without_its_reviewed_transition(self):
        """#68: a history-only change, or an extra entry riding on a real one, never passes the boundary."""
        import shutil
        from scl.chronology import _canonical, _digest
        from scl.governance import verify_transition

        self.change("Recorded edit", [{"op": "update_record", "id": "requirement-book-local",
                                       "patch": {"description": "Book note recorded through the service."}}],
                    datetime(2026, 12, 7, 10, tzinfo=UTC))
        base = Path(self.tmp.name) / "base"
        shutil.copytree(self.root, base)
        segment = Journal(JsonStorage(self.root)).segments()[0]
        original = segment.read_text()

        def fabricated(after):
            entry = dict(after)
            entry.update(seq=after["seq"] + 1, previous=_digest(after), recorded_at="2026-12-07T11:00:00.000000Z",
                         proposal_id="proposal-000000000000000000000000", title="Fabricated", reviewer="nobody",
                         prior_state_digest=after["state_digest"], changes=[])
            return _canonical(entry).decode()

        # History only: a well-chained entry appended with no model change.
        last = json.loads(original.splitlines()[-1])
        segment.write_text(original + fabricated(last) + "\n")
        self.assertEqual(verify_transition(base, self.root, self.service.approval)[0].rule, "governance.history")
        segment.write_text(original)
        self.assertEqual(verify_transition(base, self.root, self.service.approval), [])

        # A real reviewed transition with one fabricated entry riding on it.
        self.change("Second edit", [{"op": "update_record", "id": "requirement-book-local",
                                     "patch": {"description": "Book note, edited again."}}],
                    datetime(2026, 12, 7, 10, 30, tzinfo=UTC))
        self.assertEqual(verify_transition(base, self.root, self.service.approval), [])
        extended = segment.read_text()
        segment.write_text(extended + fabricated(json.loads(extended.splitlines()[-1])) + "\n")
        self.assertEqual(verify_transition(base, self.root, self.service.approval)[0].rule, "governance.history")

    def test_trusted_boundary_checks_classification_history_and_file(self):
        import shutil
        from scl.governance import verify_transition

        base = Path(self.tmp.name) / "base"
        shutil.copytree(self.root, base)
        current = self.service.execute("get_classification")["data"]
        current["document"]["groups"][0]["labels"].append("reviewed")
        result = self.service.execute("put_classification", document=current["document"],
                                      expected_classification_revision=current["revision"])
        self.assertEqual(result["status"], "ok", result)
        self.assertEqual(verify_transition(base, self.root, self.service.approval), [])
        segment = Journal(JsonStorage(self.root), "classification").segments()[0]
        original = json.loads(segment.read_text())
        tampered = original | {"revision": "0" * 64}
        segment.write_text(json.dumps(tampered) + "\n")
        self.assertEqual(verify_transition(base, self.root, self.service.approval)[0].rule, "governance.history")
        segment.write_text(json.dumps(original) + "\n")
        path = self.root / "classification.json"
        path.write_bytes(path.read_bytes() + b" ")
        self.assertEqual(verify_transition(base, self.root, self.service.approval)[0].rule, "governance.history")

    def test_unrecorded_changes_are_diagnosed_not_absorbed(self):
        self.change("Recorded edit", [{"op": "update_record", "id": "requirement-book-local",
                                       "patch": {"description": "Book note recorded through the service."}}],
                    datetime(2026, 12, 7, 10, tzinfo=UTC))
        self.change("Second recorded edit", [{"op": "update_record", "id": "requirement-research-local",
                                              "patch": {"description": "Research note recorded through the service."}}],
                    datetime(2026, 12, 7, 10, 45, tzinfo=UTC))
        self.clock.now = datetime(2026, 12, 7, 11, tzinfo=UTC)
        self.assertEqual(self.record("requirement-book-local", as_of="2026-12-07T10:30:00Z")["status"], "ok")
        records = self.root / "knowledge" / "nodes" / "records.json"
        nodes = json.loads(records.read_text())
        next(n for n in nodes if n["id"] == "requirement-book-local")["description"] = "Edited by hand, outside the service."
        records.write_text(json.dumps(nodes, indent=2) + "\n")
        refused = self.record("requirement-book-local", as_of="2026-12-07T10:30:00Z")
        self.assertEqual(refused["findings"][0]["rule"], "history.unavailable")
        self.assertIn("outside the service", refused["findings"][0]["message"])
        self.assertFalse(self.service.execute("get_history")["data"]["verified"])

        # A later service commit records forward from the hand-edited state; the gap stays visible.
        self.change("After the gap", [{"op": "update_record", "id": "requirement-worship-local",
                                       "patch": {"description": "Worship note after an unrecorded edit."}}],
                    datetime(2026, 12, 7, 12, tzinfo=UTC))
        self.clock.now = datetime(2026, 12, 7, 13, tzinfo=UTC)
        self.assertEqual(self.record("requirement-book-local", as_of="2026-12-07T12:30:00Z")["status"], "ok")
        for before_gap in ("2026-12-07T10:30:00Z", "2026-12-07T10:50:00Z"):
            gap = self.record("requirement-book-local", as_of=before_gap)
            self.assertEqual(gap["findings"][0]["rule"], "history.unavailable")
            self.assertIn("unrecorded change follows transaction 2", gap["findings"][0]["message"])
        history = self.service.execute("get_history")["data"]
        self.assertEqual((history["verified"], history["gaps"]), (True, [2]))

        # Tampering with the journal breaks its chain.
        segment = Journal(JsonStorage(self.root)).segments()[0]
        lines = segment.read_text().splitlines()
        first = json.loads(lines[0])
        first["title"] = "Rewritten title"
        lines[0] = json.dumps(first, sort_keys=True, separators=(",", ":"))
        segment.write_text("\n".join(lines) + "\n")
        history = self.service.execute("get_history")["data"]
        self.assertFalse(history["verified"])
        self.assertIn("does not link", history["problems"][0])

    def test_a_current_read_does_not_attribute_unrecorded_changes(self):
        self.change("Recorded edit", [{"op": "update_record", "id": "requirement-book-local",
                                       "patch": {"description": "Book note recorded through the service."}}],
                    datetime(2026, 12, 7, 10, tzinfo=UTC))
        clean = self.service.execute("analyse_impact", record_id="requirement-book-local", change_kind="internal")["data"]["time"]
        self.assertEqual((clean["transaction"], clean.get("unrecorded_changes")), (1, None))
        records = self.root / "knowledge" / "nodes" / "records.json"
        nodes = json.loads(records.read_text())
        next(n for n in nodes if n["id"] == "requirement-book-local")["description"] = "Edited by hand, outside the service."
        records.write_text(json.dumps(nodes, indent=2) + "\n")
        drifted = self.service.execute("analyse_impact", record_id="requirement-book-local", change_kind="internal")["data"]["time"]
        self.assertIsNone(drifted["transaction"])
        self.assertIsNone(drifted["recorded_at"])
        self.assertTrue(drifted["unrecorded_changes"])
        self.assertEqual(drifted["last_recorded"], {"transaction": 1, "recorded_at": "2026-12-07T10:00:00.000000Z"})

    def test_a_failed_commit_leaves_neither_model_nor_journal_changed(self):
        before = {p: p.read_bytes() for p in (self.root / "knowledge").rglob("*.json")}
        revision = self.service.execute("get_model_revision")["model_revision"]
        proposal_id = self.service.execute("propose_change", title="Interrupted", expected_revision=revision,
                                           origin="human-authored", author="test", changes=[{
                                               "op": "update_record", "id": "requirement-book-local",
                                               "patch": {"description": "Book note that never lands."}}])["data"]["proposal_id"]
        self.service.execute("approve_change", proposal_id=proposal_id, identity="test-reviewer", expected_revision=revision)
        original = JsonStorage._replace

        def failing(storage, relative, data):
            if relative.endswith(".jsonl"):
                raise OSError("disk full")
            return original(storage, relative, data)

        with mock.patch.object(JsonStorage, "_replace", failing):
            failed = self.service.execute("commit_change", proposal_id=proposal_id, expected_revision=revision)
        self.assertEqual(failed["findings"][0]["rule"], "storage.failure")
        self.assertEqual({p: p.read_bytes() for p in (self.root / "knowledge").rglob("*.json")}, before)
        self.assertEqual(Journal(JsonStorage(self.root)).entries(), [])

    def test_reads_do_not_write_and_legacy_pins_are_not_rebased(self):
        self.change("One edit", [{"op": "update_record", "id": "requirement-book-local",
                                  "patch": {"description": "Book note for read checks."}}], datetime(2026, 12, 7, 10, tzinfo=UTC))
        snapshot = {p: p.read_bytes() for p in self.root.rglob("*") if p.is_file() and ".scl/lock" not in p.as_posix()}
        self.record("requirement-book-local", as_of="2026-12-07")
        self.service.execute("find_records", query="book", as_of="2026-12-07")
        self.service.execute("get_history")
        self.assertEqual({p: p.read_bytes() for p in self.root.rglob("*") if p.is_file() and ".scl/lock" not in p.as_posix()}, snapshot)
        # A legacy-pinned realisation is not rebased: a dated read is partial and says why.
        scoped = self.record("requirement-book-local", as_of="2026-12-07", realisation="realisation-book")["data"]
        self.assertEqual(scoped["record"]["description"], "Book note for read checks.")
        self.assertEqual((scoped["context"]["status"], scoped["context"]["rule"], scoped["context"]["complete"]),
                         ("unresolved", "history.legacy", False))
        trace = self.service.execute("get_trace", record_id="requirement-book-local", realisation="realisation-book", as_of="2026-12-07")
        self.assertEqual(trace["findings"][0]["rule"], "history.legacy")
        both = self.record("requirement-book-local", as_of="2026-12-07", revision="a" * 64)
        self.assertEqual(both["findings"][0]["rule"], "history.scope")

    def test_cli_reads_history_and_as_of(self):
        self.change("CLI edit", [{"op": "update_record", "id": "requirement-book-local",
                                  "patch": {"description": "Book note read through the CLI."}}])
        run = lambda op, payload: json.loads(subprocess.run(
            [sys.executable, "-m", "scl", "api", op, "--json", json.dumps(payload)],
            cwd=self.root, capture_output=True, text=True, check=False,
            env={"PYTHONPATH": str(ROOT / "src" / "tooling"), "PATH": "/usr/bin:/bin"}).stdout)
        history = run("get_history", {})
        self.assertEqual(history["data"]["transactions"], 1, history)
        as_of = run("get_record", {"record_id": "requirement-book-local", "as_of": "2099-01-01"})
        self.assertEqual(as_of["data"]["record"]["description"], "Book note read through the CLI.", as_of)

    def test_growth_is_per_change_not_per_model(self):
        base = datetime(2026, 12, 7, tzinfo=UTC)
        model_bytes = sum(p.stat().st_size for p in (self.root / "knowledge" / "nodes").glob("*.json"))
        count = 40
        started = time.perf_counter()
        for index in range(count):
            self.change(f"Edit {index}", [{"op": "update_record", "id": "requirement-book-local",
                                           "patch": {"description": f"Book note, edit number {index}."}}],
                        base + timedelta(minutes=index))
        elapsed = time.perf_counter() - started
        journal = sum(p.stat().st_size for p in Journal(JsonStorage(self.root)).segments())
        self.assertLess(journal / count, model_bytes / 4, (journal, model_bytes))
        self.clock.now = base + timedelta(days=1)
        started = time.perf_counter()
        middle = self.record("requirement-book-local", as_of=(base + timedelta(minutes=count // 2)).isoformat())["data"]
        self.assertEqual(middle["record"]["description"], f"Book note, edit number {count // 2}.")
        self.assertLess(time.perf_counter() - started, 2.0)
        self.assertLess(elapsed / count, 2.0)


if __name__ == "__main__":
    unittest.main()
