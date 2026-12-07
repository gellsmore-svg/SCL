"""#70: an export is untrusted, inert data, and "verified" is integrity, not trust.

Code-like text and package or execution directives inside an export are never
acted on: verification runs with process execution, dynamic import, eval and
exec made to fail if touched, and still verifies a legitimate export whose
text describes code. Unknown directive fields are rejected even when the
digest is recomputed to match.
"""

from __future__ import annotations

import builtins
import importlib
import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent))
from coherent_fixture import write_project
from test_service import ROOT  # noqa: F401

from scl.baseline import INTEGRITY, ExportedModel, export_digest, verify_export
from scl.service import ModelService

CODE_TEXT = "__import__('os').system('touch PWNED'); eval('1+1'); pip install evil-package"


def forbidden(*_args, **_kwargs):
    raise AssertionError("verification tried to execute or import something named in data")


class InertExportTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name) / "project"
        write_project(self.root)
        self.service = ModelService(self.root)

    def tearDown(self):
        self.tmp.cleanup()

    def commit(self, changes):
        revision = self.service.execute("get_model_revision")["model_revision"]
        proposed = self.service.execute("propose_change", title="Change", changes=changes, expected_revision=revision,
                                        origin="human-authored", author="test")
        self.assertEqual(proposed["data"]["validation_status"], "valid", proposed)
        pid = proposed["data"]["proposal_id"]
        self.service.execute("approve_change", proposal_id=pid, identity="test-reviewer", expected_revision=revision)
        self.assertEqual(self.service.execute("commit_change", proposal_id=pid, expected_revision=revision)["status"], "ok")

    def export_with_code_text(self):
        (self.root / "docs").mkdir(exist_ok=True)
        (self.root / "docs" / "basis.md").write_text(f"# Basis\n\nimport os\nos.system('touch PWNED')\n{CODE_TEXT}\n", encoding="utf-8")
        changes = [{"op": "declare_source", "source": {"alias": "basis", "path": "docs/basis.md", "ref": "basis-v1"}}]
        for node in json.loads((self.root / "knowledge/nodes/records.json").read_text()):
            if node["type"] in {"Intent", "Outcome", "Model", "Requirement"}:
                patch = {"metadata": {"evidence": ["basis:docs/basis.md#Basis"]}}
                if node["id"] == "requirement-research-local":
                    patch["description"] = f"The research note quotes code as text: {CODE_TEXT}"
                change = {"op": "update_record", "id": node["id"], "patch": patch}
                if node.get("metadata", {}).get("authority", {}).get("kind") == "foundation":
                    change["foundation_change"] = True
                changes.append(change)
        self.commit(changes)
        exported = self.service.execute("export_model", include_sources=True)
        self.assertEqual(exported["status"], "ok", exported)
        return exported["data"]

    def test_code_like_text_is_verified_as_data_and_never_run(self):
        document = self.export_with_code_text()
        cwd = Path.cwd()
        with tempfile.TemporaryDirectory() as elsewhere, \
                mock.patch.object(subprocess, "run", forbidden), mock.patch.object(subprocess, "Popen", forbidden), \
                mock.patch.object(os, "system", forbidden), mock.patch.object(importlib, "import_module", forbidden), \
                mock.patch.object(builtins, "eval", forbidden), mock.patch.object(builtins, "exec", forbidden):
            os.chdir(elsewhere)
            try:
                report = verify_export(document)
                model = ExportedModel(document)
            finally:
                os.chdir(cwd)
            self.assertEqual(list(Path(elsewhere).iterdir()), [])
        self.assertTrue(report["verified"], report)
        self.assertEqual(report["meaning"], INTEGRITY)
        self.assertIn(CODE_TEXT, model.get_record("requirement-research-local")["description"])
        self.assertFalse((self.root / "PWNED").exists())

    def test_directive_fields_are_rejected_even_with_a_matching_digest(self):
        document = self.export_with_code_text()
        for field, value in (("execute", CODE_TEXT), ("requires", ["evil-package"]), ("on_load", "scl.cli:main")):
            with self.subTest(field=field):
                tampered = json.loads(json.dumps(document))
                tampered[field] = value
                tampered["digest"] = export_digest(tampered)
                report = verify_export(tampered)
                self.assertFalse(report["verified"])
                self.assertIn("unknown export fields", report["problems"])
        tampered = json.loads(json.dumps(document))
        tampered["sources"][0]["install"] = "evil-package"
        tampered["digest"] = export_digest(tampered)
        report = verify_export(tampered)
        self.assertFalse(report["verified"])
        self.assertTrue(any("invalid source declaration" in problem for problem in report["problems"]), report)

    def test_verified_does_not_mean_trusted(self):
        document = self.export_with_code_text()
        report = verify_export(document)
        self.assertIn("not authenticity, trust or authorship", report["meaning"])
        self.assertIn("not a signature", report["meaning"])


if __name__ == "__main__":
    unittest.main()
