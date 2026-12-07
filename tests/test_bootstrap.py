"""#75: a supported bootstrap for an empty SCL product project.

bootstrap_project writes only the minimal scaffold (imk.json, the shipped
metamodel, empty arrays, the register header), refuses to touch an existing
project, rolls back a failed write, and returns the initial revision with a
validation result. It runs before a project exists, through the same CLI and
MCP contract as every other operation.
"""

from __future__ import annotations

import builtins
import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent))
from test_proposal_coverage import first_proposal
from test_service import ROOT

from scl.service import ModelService, execute

PACKAGED = ROOT / "src" / "tooling" / "scl" / "metamodels"


def tree(root: Path) -> dict:
    return {str(p.relative_to(root)): p.read_bytes() for p in sorted(root.rglob("*")) if p.is_file()}


class BootstrapTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name) / "product"
        self.root.mkdir()

    def tearDown(self):
        self.tmp.cleanup()

    def test_an_empty_directory_becomes_a_valid_project_ready_for_its_first_proposal(self):
        made = execute(self.root, "bootstrap_project", model="knowledge", metamodel_version="2.1.0", model_id="example-product")
        self.assertEqual(made["status"], "ok", made)
        data = made["data"]
        self.assertEqual(data["created"], [".gitattributes", "imk.json", "knowledge/metamodel.json", "knowledge/nodes/records.json",
                                           "knowledge/relationships/links.json", "meta/open-questions.md"])
        self.assertEqual(data["validation"], {"status": "ok", "findings": []})
        self.assertEqual((self.root / "knowledge/metamodel.json").read_bytes(), (ROOT / "src/schemas/iomr-metamodel-2.1.0.json").read_bytes())
        service = ModelService(self.root)
        self.assertEqual(service.execute("get_model_revision")["model_revision"], made["model_revision"])
        self.assertEqual(service.execute("get_context")["data"]["model_id"], "example-product")
        proposed = service.execute("propose_change", title="First model", changes=first_proposal(),
                                   expected_revision=made["model_revision"], origin="ai-inferred", author="test")
        self.assertEqual(proposed["data"]["validation_status"], "valid", proposed)
        self.assertEqual(json.loads((self.root / "knowledge/nodes/records.json").read_text()), [])

    def test_released_metamodel_is_supported(self):
        made = execute(self.root, "bootstrap_project", metamodel_version="2.0.0")
        self.assertEqual((made["status"], made["data"]["validation"]["status"]), ("ok", "ok"), made)
        self.assertEqual((self.root / "knowledge/metamodel.json").read_bytes(),
                         (ROOT / "release-candidates/v0.4.0/iomr-kit/meta/iomr-model/metamodel.json").read_bytes())
        self.assertNotIn("model_id", json.loads((self.root / "imk.json").read_text()))

    def test_an_adopting_repository_with_its_own_documents_validates(self):
        (self.root / "docs").mkdir()
        (self.root / "docs" / "open-questions.md").write_text("# Runtime notes\n", encoding="utf-8")
        made = execute(self.root, "bootstrap_project", model_id="adopter")
        self.assertEqual(made["data"]["validation"]["status"], "ok", made)

    def test_refusals_write_nothing(self):
        cases = [
            ({"model": "../outside"}, "bootstrap.model"), ({"model": "meta"}, "bootstrap.model"), ({"model": ".scl/x"}, "bootstrap.model"),
            ({"model": "/abs"}, "bootstrap.model"), ({"model_id": "Bad Id"}, "bootstrap.model_id"),
            ({"metamodel_version": "3.0.0"}, "bootstrap.version"), ({"unknown": 1}, "request.shape"),
        ]
        for params, rule in cases:
            with self.subTest(params=params):
                before = tree(self.root)
                refused = execute(self.root, "bootstrap_project", **params)
                self.assertEqual(refused["findings"][0]["rule"], rule, refused)
                self.assertEqual(tree(self.root), before)
        (self.root / "knowledge").mkdir()
        (self.root / "knowledge" / "notes.txt").write_text("existing", encoding="utf-8")
        self.assertEqual(execute(self.root, "bootstrap_project")["findings"][0]["rule"], "bootstrap.exists")
        (self.root / "knowledge" / "notes.txt").unlink()
        (self.root / "meta").mkdir()
        (self.root / "meta" / "open-questions.md").write_text("# Existing\n", encoding="utf-8")
        before = tree(self.root)
        self.assertEqual(execute(self.root, "bootstrap_project")["findings"][0]["rule"], "bootstrap.exists")
        self.assertEqual(tree(self.root), before)

    def test_an_existing_project_is_never_overwritten(self):
        execute(self.root, "bootstrap_project", model_id="first")
        before = tree(self.root)
        again = execute(self.root, "bootstrap_project", model_id="second")
        self.assertEqual(again["findings"][0]["rule"], "bootstrap.exists")
        self.assertEqual(tree(self.root), before)

    def test_a_failed_write_leaves_nothing_behind(self):
        real_open = builtins.open
        calls = {"n": 0}

        def failing(path, mode="r", *args, **kwargs):
            if mode == "xb":
                calls["n"] += 1
                if calls["n"] == 3:
                    raise OSError("disk full")
            return real_open(path, mode, *args, **kwargs)

        with mock.patch("builtins.open", failing):
            with self.assertRaises(OSError):
                from scl.bootstrap import bootstrap_project
                bootstrap_project(self.root, model_id="interrupted")
        self.assertEqual(list(self.root.iterdir()), [])

    def test_cli_bootstraps_the_current_directory(self):
        completed = subprocess.run([sys.executable, "-m", "scl", "api", "bootstrap_project", "--json", json.dumps({"model_id": "cli-product"})],
                                   cwd=self.root, capture_output=True, text=True, check=False,
                                   env={"PYTHONPATH": str(ROOT / "src" / "tooling"), "PATH": "/usr/bin:/bin"})
        response = json.loads(completed.stdout)
        self.assertEqual((response["status"], response["data"]["model_id"]), ("ok", "cli-product"), completed.stderr)
        self.assertTrue((self.root / "imk.json").is_file())

    def test_packaged_metamodels_equal_their_canonical_sources(self):
        self.assertEqual((PACKAGED / "iomr-evolved-2.1.0.json").read_bytes(), (ROOT / "src/schemas/iomr-metamodel-2.1.0.json").read_bytes())
        self.assertEqual((PACKAGED / "iomr-evolved-2.0.0.json").read_bytes(), (ROOT / "meta/iomr-model/metamodel.json").read_bytes())


if __name__ == "__main__":
    unittest.main()
