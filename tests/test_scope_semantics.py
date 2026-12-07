"""OQ-006 acceptance evidence: label-group scope semantics, one clause per test.

Owner direction (#89, decision 6): an omitted dimension is unrestricted, an
explicit empty list matches nothing, null is invalid, dimensions combine with
AND and values with OR, and closure is the default selection. A required
group (min 1) with no assignments flags exactly the records in its scope.
"""

from __future__ import annotations

import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from coherent_fixture import write_project
from test_service import ROOT  # noqa: F401

from scl.foundations import _context_selection, classification_findings
from scl.storage import JsonStorage

OWNED = {"requirement-research-local": "domain-scripture", "requirement-book-local": "domain-narrative",
         "requirement-worship-local": "domain-worship"}


class ScopeSemanticsTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        root = Path(self.tmp.name) / "project"
        write_project(root)
        self.loaded = JsonStorage(root).load()
        self.requirements = {n["id"] for n in self.loaded.nodes if n["type"] == "Requirement"}

    def tearDown(self):
        self.tmp.cleanup()

    def scope(self, **dimensions):
        group = {"id": "probe.required", "namespace": "probe", "name": "required", "labels": ["x"], "min": 1, "max": 1,
                 **dimensions}
        findings = classification_findings({"groups": [group], "assignments": []}, self.loaded)
        return findings, {f.record_id for f in findings if "probe.required" in f.message and f.record_id}

    def test_an_omitted_dimension_is_unrestricted(self):
        _, flagged = self.scope(entity_types=["Requirement"])
        self.assertEqual(flagged, self.requirements)

    def test_an_explicit_empty_list_matches_nothing(self):
        findings, flagged = self.scope(entity_types=["Requirement"], domains=[])
        self.assertEqual(flagged, set())

    def test_null_is_invalid_not_coerced(self):
        findings, flagged = self.scope(entity_types=["Requirement"], domains=None)
        self.assertIn(("classification.scope", "domains is null. Omit it to leave the dimension unrestricted."),
                      {(f.rule, f.message) for f in findings})
        self.assertEqual(flagged & self.requirements, set())

    def test_dimensions_combine_with_and(self):
        _, flagged = self.scope(entity_types=["Requirement"], domains=["domain-scripture"])
        self.assertEqual(flagged, {"requirement-research-local"})

    def test_values_combine_with_or(self):
        _, flagged = self.scope(entity_types=["Requirement"], domains=["domain-scripture", "domain-narrative"])
        self.assertEqual(flagged, {"requirement-research-local", "requirement-book-local"})

    def test_closure_is_the_default_selection(self):
        realisation = next(n for n in self.loaded.nodes if n["id"] == "realisation-research")
        self.assertNotIn("context_selection", realisation.get("metadata", {}))
        self.assertEqual(_context_selection(realisation), "closure")


if __name__ == "__main__":
    unittest.main()
