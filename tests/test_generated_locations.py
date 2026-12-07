"""#79: generated traceability documents can be placed where a product repository wants them.

imk.json may set `generated.traceability` (a Markdown file) and
`generated.requirements` (a directory for the role narratives). Defaults are
unchanged. Every writer, protector and checker uses the same layout, and a
bad layout is refused rather than ignored.
"""

from __future__ import annotations

import json
import shutil
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from test_proposal_coverage import first_proposal, scaffold
from test_service import ROOT  # noqa: F401

from scl.export import generated_findings, write_generated
from scl.governance import verify_transition
from scl.service import ModelService
from scl.storage import JsonStorage

DEFAULTS = {"TRACEABILITY.md"} | {f"docs/REQUIREMENTS-{r}{s}.md" for r in ("developer", "tester", "power-user") for s in ("", "-appendix")}
CONFIGURED = {"model-docs/TRACEABILITY.md"} | {f"model-docs/roles/REQUIREMENTS-{r}{s}.md"
                                                for r in ("developer", "tester", "power-user") for s in ("", "-appendix")}


class GeneratedLocationTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name) / "product"
        scaffold(self.root)

    def tearDown(self):
        self.tmp.cleanup()

    def configure(self, generated):
        path = self.root / "imk.json"
        config = json.loads(path.read_text())
        if generated is None:
            config.pop("generated", None)
        else:
            config["generated"] = generated
        path.write_text(json.dumps(config, indent=2) + "\n")

    def preview(self):
        service = ModelService(self.root)
        revision = service.execute("get_model_revision")["model_revision"]
        proposed = service.execute("propose_change", title="First model", changes=first_proposal(), expected_revision=revision,
                                   origin="ai-inferred", author="test")
        self.assertEqual(proposed["status"], "ok", proposed)
        preview = service.execute("preview_change", proposal_id=proposed["data"]["proposal_id"])
        return service, proposed["data"]["proposal_id"], set(preview["data"]["generated_files"]) - {"meta/open-questions.md"}

    def test_defaults_are_unchanged(self):
        _service, _pid, files = self.preview()
        self.assertTrue(files <= DEFAULTS, files)
        self.assertIn("TRACEABILITY.md", files)

    def test_configured_locations_are_used_by_every_writer_and_checker(self):
        self.configure({"traceability": "model-docs/TRACEABILITY.md", "requirements": "model-docs/roles"})
        base = Path(self.tmp.name) / "base"
        shutil.copytree(self.root, base)
        service, proposal_id, files = self.preview()
        self.assertTrue(files <= CONFIGURED, files)
        self.assertIn("model-docs/TRACEABILITY.md", files)
        revision = service.execute("get_model_revision")["model_revision"]
        service.execute("approve_change", proposal_id=proposal_id, identity="test-reviewer", expected_revision=revision)
        self.assertEqual(service.execute("commit_change", proposal_id=proposal_id, expected_revision=revision)["status"], "ok")
        self.assertTrue((self.root / "model-docs/TRACEABILITY.md").is_file())
        self.assertFalse(any((self.root / name).exists() for name in DEFAULTS))
        # The trusted replay reproduces the commit with the configured layout.
        self.assertEqual(verify_transition(base, self.root, service.approval), [])
        # The configured outputs are protected: a hand edit changes the revision and is reported as drift.
        storage = JsonStorage(self.root)
        self.assertTrue(CONFIGURED & set(storage.protected_paths()) >= {"model-docs/TRACEABILITY.md"})
        before = service.execute("get_model_revision")["model_revision"]
        target = self.root / "model-docs/TRACEABILITY.md"
        target.write_text(target.read_text() + "\nedited by hand\n")
        self.assertNotEqual(service.execute("get_model_revision")["model_revision"], before)
        self.assertTrue(any("model-docs/TRACEABILITY.md" in f.message for f in generated_findings(self.root, storage.load())))
        write_generated(self.root, storage.load())
        self.assertEqual(generated_findings(self.root, storage.load()), [])
        # A declared source cannot alias a generated output.
        from scl.contracts import ServiceError
        with self.assertRaises(ServiceError) as refused:
            JsonStorage(self.root).source_path({"alias": "trace", "path": "model-docs/TRACEABILITY.md", "ref": "v1"})
        self.assertIn("cannot alias", str(refused.exception.findings[0].message))

    def test_bad_layouts_are_refused(self):
        cases = [{"traceability": "/abs/TRACEABILITY.md"}, {"requirements": "../outside"}, {"requirements": "knowledge/docs"},
                 {"traceability": "meta/TRACEABILITY.md"}, {"traceability": "TRACEABILITY.txt"}, {"elsewhere": "x"},
                 {"requirements": ".scl/docs"}, "docs"]
        for generated in cases:
            with self.subTest(generated=generated):
                self.configure(generated)
                result = ModelService(self.root).execute("get_model_revision")
                self.assertEqual(result["findings"][0]["rule"], "storage.path", result)
        self.configure(None)
        config = json.loads((self.root / "imk.json").read_text())
        config["sources"] = [{"alias": "brief", "path": "docs/REQUIREMENTS-tester.md", "ref": "v1"}]
        (self.root / "imk.json").write_text(json.dumps(config))
        self.assertEqual(ModelService(self.root).execute("get_model_revision")["findings"][0]["rule"], "storage.path")


if __name__ == "__main__":
    unittest.main()
