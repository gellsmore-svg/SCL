"""Chronology-first step 3 (#62): explicit, lossless migration of legacy pins.

A pinned consumer is moved only by a reviewed proposal. The plan reports what
the archive holds, whether the pinned meaning still equals the current
foundation, and when the recorded journal shows the foundation with that
meaning. Archived revisions stay byte-identical and readable by revision. A
pin the journal cannot place stays undated; no date is invented. A dated read
of a pinned consumer resolves only where its pin equals the recorded meaning.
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
from test_service import ROOT  # noqa: F401
from legacy_pins import archive, install_pin, legacy_archives

from scl.service import ModelService
from scl.storage import JsonStorage

UTC = timezone.utc
FOUNDATION = {"context": "foundation-shared", "kind": "foundation"}


def at(hour, minute=0):
    return datetime(2026, 12, 7, hour, minute, tzinfo=UTC)


def iso(moment):
    return moment.strftime("%Y-%m-%dT%H:%M:%SZ")


class Clock:
    now = at(9)

    def __call__(self):
        return self.now


class PinMigrationTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name) / "project"
        write_project(self.root)
        self.clock = Clock()
        self.service = ModelService(self.root, clock=self.clock)

    def tearDown(self):
        self.tmp.cleanup()

    def change(self, title, changes, when):
        before = JsonStorage(self.root).load()
        self.clock.now = when
        revision = self.service.execute("get_model_revision")["model_revision"]
        proposed = self.service.execute("propose_change", title=title, changes=changes, expected_revision=revision,
                                        origin="human-authored", author="test")
        self.assertEqual(proposed["data"]["validation_status"], "valid", proposed)
        pid = proposed["data"]["proposal_id"]
        self.service.execute("approve_change", proposal_id=pid, identity="test-reviewer", expected_revision=revision)
        committed = self.service.execute("commit_change", proposal_id=pid, expected_revision=revision)
        self.assertEqual(committed["status"], "ok", committed)
        archives = legacy_archives(self.root, before)
        if archives:
            committed["data"]["legacy_archives"] = archives
        return committed["data"]

    def legacy_contract_a(self):
        """Legacy input (#69): contract A, its archive and two pins exist before any recorded history."""
        root = self.root
        records = root / "knowledge/nodes/records.json"
        links = root / "knowledge/relationships/links.json"
        nodes = json.loads(records.read_text())
        nodes.append({"id": "requirement-input-bound", "type": "Requirement", "name": "Integer input bound",
                      "description": "The service shall accept an integer input only up to its declared maximum.",
                      "status": "planned", "metadata": {"basis": "stated", "authority": FOUNDATION,
                                                        "acceptance": "Values up to and including 100 are accepted."}})
        records.write_text(json.dumps(sorted(nodes, key=lambda n: n["id"]), indent=2) + "\n")
        edges = json.loads(links.read_text())
        for kind, source, target, why in (
            ("specifies", "requirement-input-bound", "model-shared", "The input bound constrains the shared interaction."),
            ("depends_on", "requirement-verification-local", "requirement-input-bound", "Verification checks the shared input bound."),
        ):
            edges.append({"id": f"{source}-{kind}-{target}", "type": kind, "from": source, "to": target, "rationale": why})
        links.write_text(json.dumps(sorted(edges, key=lambda e: e["id"]), indent=2) + "\n")
        self.a = archive(root)
        install_pin(root, "realisation-delivery", self.a, "exact")
        install_pin(root, "realisation-verification", self.a, "exact")

    def history(self, move_to_b=True):
        """Legacy pins to A; recorded history begins at 10:00; contract B at 11:00 unless told otherwise."""
        self.legacy_contract_a()
        self.change("First recorded change", [{"op": "update_record", "id": "requirement-research-local",
                                               "patch": {"description": "A research note, edited after the upgrade."}}], at(10))
        if move_to_b:
            self.change("Contract B", [{"op": "update_record", "id": "requirement-input-bound", "foundation_change": True,
                                        "patch": {"metadata": {"acceptance": "Values up to and including 120 are accepted."}}}],
                        at(11))
        self.clock.now = at(12)

    def plan(self, **params):
        result = self.service.execute("plan_pin_migration", **params)
        self.assertEqual(result["status"], "ok", result)
        return {item["realisation"]: item for item in result["data"]["references"]}, result["data"]

    def test_plan_reports_archive_meaning_and_recorded_dates(self):
        self.history()
        items, data = self.plan()
        self.assertEqual((data["dry_run"], data["writes"], data["history"]), (True, False, "recorded"))
        delivery, verification, research = items["realisation-delivery"], items["realisation-verification"], items["realisation-research"]
        self.assertEqual((delivery["meaning"], delivery["archive"]["status"]), ("diverged", "resolved"))
        self.assertEqual((delivery["recorded"]["from"], delivery["recorded"]["first_transaction"]), ("2026-12-07T10:00:00.000000Z", 1))
        self.assertEqual(verification["meaning"], "diverged")
        self.assertEqual(verification["differing_records"], ["requirement-input-bound"])
        self.assertEqual(verification["recorded"]["until"], "2026-12-07T11:00:00.000000Z")
        self.assertFalse(verification["recorded"]["still_current"])
        self.assertIn("differs from the pinned meaning", verification["changes"][1]["relationship"]["rationale"])
        # The fixture's research pin names no archived revision: unknown and undated, not guessed.
        self.assertEqual((research["archive"]["status"], research["meaning"], research["recorded"]), ("unavailable", "unknown", None))
        self.assertEqual(research["undated_reason"], "No recorded transaction had this foundation meaning.")
        only, _ = self.plan(realisation="realisation-verification")
        self.assertEqual(set(only), {"realisation-verification"})

    def test_migration_is_explicit_and_keeps_the_archive(self):
        self.history()
        archive = self.root / "revisions" / f"{self.a}.json"
        archived = archive.read_bytes()
        before = {p.name: p.read_bytes() for p in (self.root / "revisions").glob("*.json")}
        plan_tree = {p: p.read_bytes() for p in self.root.rglob("*") if p.is_file() and p.name != "lock"}
        items, _ = self.plan()
        self.assertEqual({p: p.read_bytes() for p in self.root.rglob("*") if p.is_file() and p.name != "lock"}, plan_tree)
        verification = items["realisation-verification"]

        # Before migration: current scoped read of the pinned consumer still uses its pin (A).
        pinned = self.service.execute("get_record", record_id="requirement-input-bound", realisation="realisation-verification")["data"]
        self.assertIn("100", pinned["record"]["metadata"]["acceptance"])

        self.change("Migrate verification", verification["changes"], at(12))
        self.clock.now = at(13)
        # The archive is untouched and still readable, labelled as undated.
        self.assertEqual(archive.read_bytes(), archived)
        self.assertEqual({p.name: p.read_bytes() for p in (self.root / "revisions").glob("*.json") if p.name in before}, before)
        read = self.service.execute("get_record", record_id="requirement-input-bound", revision=self.a)["data"]
        self.assertIn("100", read["record"]["metadata"]["acceptance"])
        self.assertEqual(read["archive"]["dated"], False)
        # After migration the consumer follows current meaning (B) by decision.
        now = self.service.execute("get_record", record_id="requirement-input-bound", realisation="realisation-verification")["data"]
        self.assertIn("120", now["record"]["metadata"]["acceptance"])
        self.assertEqual(now["context"]["pins"], {})
        # Its recorded past is still there by date: inside the interval where its pin equalled the foundation.
        then = self.service.execute("get_record", record_id="requirement-input-bound", realisation="realisation-verification",
                                    as_of=iso(at(10, 30)))["data"]
        self.assertIn("100", then["record"]["metadata"]["acceptance"])
        self.assertEqual(then["context"]["pins"], {"foundation-shared": self.a})
        # Between contract B and the migration its pin named a meaning the model no longer held: refused.
        between = self.service.execute("get_record", record_id="requirement-input-bound", realisation="realisation-verification",
                                       as_of=iso(at(11, 30)))
        self.assertEqual(between["findings"][0]["rule"], "history.legacy")
        # The removed pinned edge is kept in history.
        edge = self.service.execute("diff_history", from_as_of=iso(at(11, 30)), id="realisation-verification-references-foundation-shared")["data"]
        [change] = edge["changes"]["items"]
        self.assertEqual(change["before"]["pin"], {"revision": self.a, "compatibility": "exact"})
        self.assertNotIn("pin", change["after"])
        self.assertIn(f"Migrated from legacy pin {self.a}", change["after"]["rationale"])

    def test_unchanged_pin_migrates_without_any_change_of_meaning(self):
        self.history(move_to_b=False)
        items, _ = self.plan()
        self.assertEqual(items["realisation-delivery"]["meaning"], "unchanged")
        self.assertTrue(items["realisation-delivery"]["recorded"]["still_current"])
        before = self.service.execute("get_trace", record_id="requirement-delivery-local", realisation="realisation-delivery")["data"]
        self.change("Migrate delivery", items["realisation-delivery"]["changes"], at(12))
        after = self.service.execute("get_trace", record_id="requirement-delivery-local", realisation="realisation-delivery")["data"]
        self.assertEqual(before["records"], after["records"])

    def test_local_changes_do_not_alter_foundation_meaning(self):
        self.history(move_to_b=False)
        items, _ = self.plan()
        self.change("Migrate delivery", items["realisation-delivery"]["changes"], at(12))
        context = lambda: self.service.execute("get_record", record_id="requirement-delivery-local",
                                               realisation="realisation-delivery")["data"]["context"]
        first = context()
        self.change("Local delivery edit", [{"op": "update_record", "id": "requirement-delivery-local",
                                             "patch": {"description": "Delivery note, edited locally."}}], at(12, 30))
        second = context()
        self.assertEqual(first["foundations"], second["foundations"])
        self.assertNotEqual(first["local_revision"], second["local_revision"])
        self.assertNotEqual(first["identity"], second["identity"])

    def test_a_project_without_chronology_is_undated(self):
        self.legacy_contract_a()
        items, data = self.plan()
        self.assertEqual(items["realisation-delivery"]["meaning"], "unchanged")
        self.assertEqual(data["history"], "unrecorded")
        self.assertTrue(all(item["recorded"] is None for item in items.values()))
        self.assertTrue(all(item["undated_reason"] == "This project has no recorded chronology." for item in items.values()))
        dated = self.service.execute("get_record", record_id="requirement-delivery-local", realisation="realisation-delivery",
                                     as_of="2026-12-07")
        self.assertEqual(dated["findings"][0]["rule"], "history.unavailable")


if __name__ == "__main__":
    unittest.main()
