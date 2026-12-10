"""Independent probes of the governed projection patch (Opus review of PR #100).

Each test states a condition the PR's own tests do not cover. Assertions encode
the behaviour a governed trust-root change should have; a failing assertion is
a finding, reported in design-work/opus-review-pr100/FINDINGS.md.
"""
import json
from pathlib import Path
import shutil
from unittest.mock import patch

from test_metamodel_projection_patch import MetamodelProjectionPatchTests

from scl.approval import ReviewerApproval
from scl.governance import verify_transition
from scl.service import ModelService


class ProjectionPatchProbes(MetamodelProjectionPatchTests):
    # Run only the probes defined here, not the inherited suite again.
    def _commit(self, change):
        proposed, revision = self.submit(change)
        pid = proposed["proposal_id"]
        self.assertEqual(self.call("approve_change", proposal_id=pid, expected_revision=revision,
                                   identity="synthetic-reviewer")["status"], "ok")
        done = self.call("commit_change", proposal_id=pid, expected_revision=revision)
        return pid, revision, done

    # --- 1. Line endings -------------------------------------------------------

    def test_probe_crlf_metamodel_gets_uniform_line_endings(self):
        self.customise()
        crlf = self.metamodel.read_bytes().replace(b"\r\n", b"\n").replace(b"\n", b"\r\n")
        self.metamodel.write_bytes(crlf)
        plan = self.plan()
        self.assertIsNotNone(plan["change"], plan["findings"])
        _pid, _rev, done = self._commit(plan["change"])
        self.assertEqual(done["status"], "ok", done)
        written = self.metamodel.read_bytes()
        bare_lf = written.replace(b"\r\n", b"").count(b"\n")
        # A CRLF file should not acquire bare LF lines: git normalisation would
        # then change the bytes that base_sha256/candidate_sha256 bind.
        self.assertEqual(bare_lf, 0, f"{bare_lf} bare LF line endings inserted into a CRLF metamodel")

    # --- 2. Present but unusable projection ------------------------------------

    def test_probe_unusable_projection_is_not_sent_to_a_refusing_planner(self):
        metamodel = self.customise()
        metamodel["semantic_projection"] = {}
        from scl.domain import canonical

        self.metamodel.write_bytes(canonical(metamodel))
        findings = self.call("validate_model")["findings"]
        plan = self.plan()
        self.assertIsNone(plan["change"])  # the add-only patch must still refuse
        for finding in findings:
            if "plan_metamodel_migration" in finding["message"]:
                self.fail("validate_model directs to the planner, which refuses: " + json.dumps(plan["findings"]))
        self.assertIn("projection.unusable", {f["rule"] for f in findings})

    # --- 3. Byte-identical hand edit without review ----------------------------

    def test_probe_identical_unreviewed_edit_is_rejected_by_trusted_replay(self):
        self.customise()
        base = self.directory / "base"
        shutil.copytree(self.root, base)
        change = self.plan()["change"]
        # Produce the exact governed bytes in a scratch copy, then hand-copy only
        # the metamodel into the candidate tree, with no proposal or receipt.
        scratch = self.directory / "scratch"
        shutil.copytree(self.root, scratch)
        self.service = ModelService(scratch, approval=ReviewerApproval())
        self.root_backup, self.root = self.root, scratch
        _pid, _rev, done = self._commit(change)
        self.assertEqual(done["status"], "ok", done)
        candidate = self.directory / "candidate"
        shutil.copytree(base, candidate)
        (candidate / "knowledge/metamodel.json").write_bytes((scratch / "knowledge/metamodel.json").read_bytes())
        findings = verify_transition(base, candidate, ReviewerApproval())
        self.assertTrue(findings, "an unreviewed but byte-identical trust-root edit was accepted")

    # --- 4. Pin compatibility spellings ----------------------------------------

    def test_probe_noncanonical_pin_compatibility_is_not_silently_accepted(self):
        from legacy_pins import archive, install_pin

        revision = archive(self.root)
        install_pin(self.root, "realisation-research", revision, compatibility="Compatible")
        self.customise()
        plan = self.plan()
        self.assertIsNone(plan["change"], "a misspelt 'Compatible' pin bypassed the compatible-pin refusal")

    # --- 5. History across the amendment ---------------------------------------

    def test_probe_amendment_is_recorded_in_history_and_earlier_reads_are_stable(self):
        self.customise()
        before_entries = self.call("get_history")["data"]["entries"]["total"]
        before = self.call("get_record", record_id="requirement-shared-meaning")
        self.assertEqual(before["status"], "ok", before)
        _pid, _rev, done = self._commit(self.plan()["change"])
        self.assertEqual(done["status"], "ok", done)
        history = self.call("get_history")["data"]["entries"]
        self.assertEqual(history["total"], before_entries + 1, "the trust-root amendment left no chronology entry")
        after = self.call("get_record", record_id="requirement-shared-meaning")
        self.assertEqual(after["data"]["record"], before["data"]["record"])

    # --- 6. Atomicity at every write position ----------------------------------

    def test_probe_failure_at_every_commit_write_restores_the_snapshot(self):
        self.customise()
        proposed, revision = self.submit(self.plan()["change"])
        pid = proposed["proposal_id"]
        self.assertEqual(self.call("approve_change", proposal_id=pid, expected_revision=revision,
                                   identity="synthetic-reviewer")["status"], "ok")
        storage = self.service.storage
        before = storage.snapshot()
        original = storage._replace
        names = []
        with patch.object(storage, "_replace", side_effect=lambda n, d: (names.append(n), original(n, d))[1]):
            probe_root = self.directory / "probe"
        # Count writes on a copy, then fail at each position on fresh copies.
        shutil.copytree(self.root, probe_root)
        probe = ModelService(probe_root, approval=ReviewerApproval())
        with patch.object(probe.storage, "_replace", side_effect=lambda n, d: (names.append(n), original.__func__(probe.storage, n, d))[1]):
            self.assertEqual(probe.execute("commit_change", proposal_id=pid, expected_revision=revision)["status"], "ok")
        self.assertGreater(len(names), 2)
        for position in range(len(names)):
            calls = {"n": 0}

            def fail_at(name, data, position=position):
                calls["n"] += 1
                if calls["n"] == position + 1:
                    raise OSError(f"injected failure at write {position}")
                original(name, data)

            with patch.object(storage, "_replace", side_effect=fail_at):
                result = self.call("commit_change", proposal_id=pid, expected_revision=revision)
            self.assertEqual(result["status"], "error", (position, result))
            self.assertEqual(storage.snapshot(), before, f"snapshot changed after failure at write {position}")

    # --- 7. Shipped projection changes between review and commit -----------------

    def test_probe_changed_shipped_projection_after_review_is_refused(self):
        self.customise()
        proposed, revision = self.submit(self.plan()["change"])
        pid = proposed["proposal_id"]
        self.assertEqual(self.call("approve_change", proposal_id=pid, expected_revision=revision,
                                   identity="synthetic-reviewer")["status"], "ok")
        import scl.metamodel_patch as module

        real = module.shipped_metamodel

        def changed(version):
            data = json.loads(real(version))
            data["semantic_projection"]["opus_probe"] = "changed after review"
            return json.dumps(data)

        before = self.service.storage.snapshot()
        with patch.object(module, "shipped_metamodel", changed):
            result = self.call("commit_change", proposal_id=pid, expected_revision=revision)
        self.assertEqual(result["status"], "error", result)
        self.assertEqual(self.service.storage.snapshot(), before)

    # --- 8. Trailing whitespace ------------------------------------------------

    def test_probe_trailing_whitespace_is_preserved_and_valid(self):
        self.customise()
        self.metamodel.write_bytes(self.metamodel.read_bytes().rstrip() + b"\n\n  \n")
        plan = self.plan()
        self.assertIsNotNone(plan["change"], plan["findings"])
        _pid, _rev, done = self._commit(plan["change"])
        self.assertEqual(done["status"], "ok", done)
        written = self.metamodel.read_bytes()
        json.loads(written)
        self.assertTrue(written.endswith(b"}\n\n  \n"))


# Do not re-run the inherited tests under this class name.
for _name in [n for n in dir(MetamodelProjectionPatchTests) if n.startswith("test_") and not n.startswith("test_probe_")]:
    setattr(ProjectionPatchProbes, _name, None)
del MetamodelProjectionPatchTests
