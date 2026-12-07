"""#76: the single question register is checked within the SCL project, not the whole repository.

The SCL framework's own gate keeps the repository-wide rule. A product
repository that adopts SCL may keep unrelated documents named
open-questions*.md elsewhere; a second register inside the SCL project
(meta/ or the model directory) is still reported.
"""

from __future__ import annotations

import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from coherent_fixture import write_project
from test_service import ROOT  # noqa: F401

from scl.questions import question_findings
from scl.service import ModelService


class QuestionScopeTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name) / "product"
        write_project(self.root)
        self.service = ModelService(self.root)

    def tearDown(self):
        self.tmp.cleanup()

    def unrelated(self):
        (self.root / "docs").mkdir(exist_ok=True)
        (self.root / "docs" / "open-questions.md").write_text("# Runtime notes\n\nUnrelated to the model.\n", encoding="utf-8")

    def rules(self, operation="validate_model"):
        result = self.service.execute(operation)
        return {f["rule"] for f in result["findings"]}, result

    def test_an_unrelated_file_elsewhere_does_not_fail_a_product_model(self):
        self.unrelated()
        rules, result = self.rules()
        self.assertEqual(result["status"], "ok", result)
        self.assertNotIn("questions.central", rules)
        scopes = self.service.execute("validate_scopes")["data"]["model"]
        self.assertNotIn("questions.central", {f["rule"] for f in scopes["findings"]})

    def test_a_second_register_inside_the_project_is_still_reported(self):
        for second in ("meta/open-questions-draft.md", "knowledge/open-questions.md"):
            path = self.root / second
            path.write_text("# Open questions\n", encoding="utf-8")
            rules, result = self.rules()
            self.assertIn("questions.central", rules, second)
            self.assertIn(second, next(f["message"] for f in result["findings"] if f["rule"] == "questions.central"))
            path.unlink()

    def test_repository_scope_keeps_the_framework_rule(self):
        self.unrelated()
        self.assertIn("questions.central", {f.rule for f in question_findings(self.root)})
        self.assertNotIn("questions.central", {f.rule for f in question_findings(self.root, "project", "knowledge")})

    def test_a_missing_register_is_still_reported(self):
        (self.root / "meta" / "open-questions.md").unlink()
        rules, _ = self.rules()
        self.assertIn("questions.fields", rules)


if __name__ == "__main__":
    unittest.main()
