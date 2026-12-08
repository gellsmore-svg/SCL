"""#89 B: a metamodel migration is one reviewed, replayable transition.

The plan used to tell a person to edit imk.json and metamodel.json by hand,
which the trusted boundary rightly rejects as unreviewed. migrate_metamodel
makes the change a proposal of its own: records are not rewritten, the
shipped metamodel is installed byte for byte, imk.json gains the version and
a stable model_id, and trusted replay reproduces it with trusted code.
"""
import json
import shutil
import sys
import unittest
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parent))
import test_service
from test_service import ROOT, requirement

from scl.approval import ReviewerApproval
from scl.contracts import ServiceError
from scl.domain import apply_changes
from scl.governance import verify_transition
from scl.model import load_model

SHIPPED = ROOT / "src/tooling/scl/metamodels"


def migration(target="2.1.0", **extra):
    return [{"op": "migrate_metamodel", "target": target, **extra}]


class MetamodelMigrationTests(unittest.TestCase):
    """Uses the 2.0.0 seed project and helpers from test_service."""
    _base = test_service.ServiceTests
    setUp, tearDown, call, approve = _base.setUp, _base.tearDown, _base.call, _base.approve

    def submit(self, changes):
        result = self.call("propose_change", title="Metamodel migration", changes=changes,
                           expected_revision=self.revision, origin="human-authored", author="tester")
        return result

    def migrate(self, target="2.1.0", **extra):
        proposed = self.submit(migration(target, **extra))
        self.assertEqual(proposed["data"]["validation_status"], "valid", proposed)
        pid = proposed["data"]["proposal_id"]
        self.approve(pid)
        committed = self.call("commit_change", proposal_id=pid, expected_revision=self.revision)
        self.assertEqual(committed["status"], "ok", committed)
        self.revision = self.call("get_model_revision")["model_revision"]
        return pid

    def refused(self, changes):
        proposed = self.submit(changes)
        data = proposed.get("data") or {}
        rules = [f["rule"] for f in proposed.get("findings", []) + data.get("validation_findings", [])]
        self.assertTrue(proposed["status"] == "error" or data.get("validation_status") == "invalid", proposed)
        return rules

    def model_files(self):
        loaded = load_model(self.root)
        return json.dumps([loaded.nodes, loaded.relationships, loaded.sources], sort_keys=True)

    def config(self):
        return json.loads((self.root / "imk.json").read_text())

    def test_governed_upgrade_keeps_every_record_and_passes_trusted_replay(self):
        base = Path(self.temp.name) / "base"
        shutil.copytree(self.root, base)
        before = self.model_files()
        validation = self.call("validate_model")["findings"]  # the seed lacks a question register either way
        plan = self.call("plan_metamodel_migration", target="2.1.0")["data"]
        self.assertEqual(plan["migration_change"], {"op": "migrate_metamodel", "target": "2.1.0"})
        self.migrate("2.1.0", model_id="example")
        self.assertEqual(self.model_files(), before)
        self.assertEqual((self.root / "knowledge/metamodel.json").read_bytes(), (SHIPPED / "iomr-evolved-2.1.0.json").read_bytes())
        self.assertEqual((self.config()["metamodelVersion"], self.config()["model_id"]), ("2.1.0", "example"))
        self.assertEqual(self.call("get_context")["data"]["model_id"], "example")
        self.assertEqual(self.call("validate_model")["findings"], validation)
        history = self.call("get_history")["data"]
        self.assertEqual((history["transactions"], history["verified"]), (1, True))
        self.assertEqual(verify_transition(base, self.root, ReviewerApproval()), [])

    def test_the_same_edit_by_hand_is_rejected_at_the_trusted_boundary(self):
        base = Path(self.temp.name) / "base"
        shutil.copytree(self.root, base)
        shutil.copy(SHIPPED / "iomr-evolved-2.1.0.json", self.root / "knowledge/metamodel.json")
        config = self.config()
        config.update(metamodelVersion="2.1.0", model_id="example")
        (self.root / "imk.json").write_text(json.dumps(config, indent=2) + "\n")
        self.assertEqual(verify_transition(base, self.root, ReviewerApproval())[0].rule, "governance.unsigned")

    def test_refusals(self):
        record = requirement("Mixed in")
        record["type"] = "Requirement"
        self.assertIn("metamodel.migration",
                      self.refused(migration("2.1.0", model_id="example") + [{"op": "add_record", "record": record}]))
        self.assertIn("metamodel.migration", self.refused(migration("2.0.0")))
        self.assertIn("metamodel.identity", self.refused(migration("1.0.0")))
        self.assertIn("metamodel.model_id", self.refused(migration("2.1.0")))
        self.assertIn("metamodel.model_id", self.refused(migration("2.1.0", model_id="Not Valid")))
        self.assertIn("metamodel.migration", self.refused(migration("2.1.0", model_id="example", records=[])))
        self.assertEqual(self.call("get_model_revision")["model_revision"], self.revision)

    def test_a_customised_metamodel_is_not_replaced(self):
        path = self.root / "knowledge/metamodel.json"
        meta = json.loads(path.read_text())
        meta["types"].append("Custom")
        path.write_text(json.dumps(meta))
        self.revision = self.call("get_model_revision")["model_revision"]
        self.assertIn("metamodel.customised", self.refused(migration("2.1.0", model_id="example")))

    def test_model_id_is_stable_once_set(self):
        self.migrate("2.1.0", model_id="example")
        self.assertEqual(self.call("plan_metamodel_migration", target="2.0.0")["data"]["migration_change"],
                         {"op": "migrate_metamodel", "target": "2.0.0", "model_id": "example"})
        self.assertIn("metamodel.model_id", self.refused(migration("2.0.0", model_id="renamed")))

    def test_downgrade_is_refused_while_2_1_records_exist(self):
        self.migrate("2.1.0", model_id="example")
        loaded = self.service.storage.load()  # load_model leaves metamodel unset
        loaded.nodes.append({"id": "proposition-only-in-2-1", "type": "Proposition", "name": "Only in 2.1",
                             "description": "A claim outside the chain.", "metadata": {"basis": "stated"}})
        with self.assertRaises(ServiceError) as caught:
            apply_changes(loaded, {"id": "proposal-x", "origin": "human-authored", "author": "tester",
                                   "changes": migration("2.0.0")})
        self.assertEqual(caught.exception.findings[0].rule, "metamodel.rollback")

    def test_round_trip_back_to_2_0_is_reviewed_and_keeps_history(self):
        base = Path(self.temp.name) / "base"
        shutil.copytree(self.root, base)
        before = self.model_files()
        self.migrate("2.1.0", model_id="example")
        proposed = self.call("update_requirement", record_id="requirement-a",
                             patch={"description": "The system shall keep the reason after migration."},
                             expected_revision=self.revision)
        pid = proposed["data"]["proposal_id"]
        self.approve(pid)
        self.assertEqual(self.call("commit_change", proposal_id=pid, expected_revision=self.revision)["status"], "ok")
        self.revision = self.call("get_model_revision")["model_revision"]
        self.migrate("2.0.0")
        self.assertEqual((self.root / "knowledge/metamodel.json").read_bytes(), (SHIPPED / "iomr-evolved-2.0.0.json").read_bytes())
        self.assertEqual((self.config()["metamodelVersion"], self.config()["model_id"]), ("2.0.0", "example"))
        self.assertNotEqual(self.model_files(), before)  # the reviewed edit stays
        history = self.call("get_history", id="requirement-a")["data"]
        self.assertTrue(history["verified"])
        self.assertEqual(verify_transition(base, self.root, ReviewerApproval()), [])

    def test_an_open_proposal_must_be_rebased_after_migration(self):
        pending = self.call("add_requirement", record=requirement("Pending rule"), parent_id="model-a",
                            expected_revision=self.revision)["data"]
        self.migrate("2.1.0", model_id="example")
        stale = self.call("validate_proposal", proposal_id=pending["proposal_id"])
        self.assertIn("revision.conflict", [f["rule"] for f in stale["data"]["validation_findings"]])
        stored = self.call("get_proposal", proposal_id=pending["proposal_id"])["data"]
        rebased = self.call("update_proposal", proposal_id=pending["proposal_id"], changes=stored["proposal"]["changes"],
                            expected_revision=self.revision, expected_proposal_revision=stored["proposal_revision"])
        self.assertEqual(rebased["data"]["validation_status"], "valid", rebased)

    def test_interrupted_migration_leaves_the_project_unchanged(self):
        proposed = self.submit(migration("2.1.0", model_id="example"))
        pid = proposed["data"]["proposal_id"]
        self.approve(pid)
        storage = self.service.storage
        before, config_bytes = storage.snapshot(), (self.root / "imk.json").read_bytes()
        original, calls = storage._replace, 0

        def fail_second(name, data):
            nonlocal calls
            calls += 1
            if calls == 2:
                raise OSError("injected disk failure")
            original(name, data)

        with patch.object(storage, "_replace", side_effect=fail_second):
            response = self.call("commit_change", proposal_id=pid, expected_revision=self.revision)
        self.assertEqual(response["status"], "error")
        self.assertEqual(storage.snapshot(), before)
        self.assertEqual((self.root / "imk.json").read_bytes(), config_bytes)
        self.assertFalse((self.root / ".scl/transaction.json").exists())


if __name__ == "__main__":
    unittest.main()
