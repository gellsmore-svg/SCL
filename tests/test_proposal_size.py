import unittest

from scl.contracts import MAX_PROPOSAL_CHANGES, ServiceError, input_schema
from scl.domain import normalize
from scl.service import ModelService


class ProposalSizeTests(unittest.TestCase):
    def test_large_atomic_replacement_preserves_complete_batch(self):
        self.assertGreaterEqual(MAX_PROPOSAL_CHANGES, 10_000)
        for count in (225, 1_000, 5_000, MAX_PROPOSAL_CHANGES):
            with self.subTest(count=count):
                changes = [
                    {"op": "declare_source", "source": {
                        "alias": f"source-{index}", "path": "README.md", "ref": "working"
                    }}
                    for index in range(count)
                ]
                self.assertEqual(normalize(changes, "ai-inferred"), changes)

    def test_replacement_retains_a_finite_limit(self):
        for changes in ([], [{"op": "declare_source"}] * (MAX_PROPOSAL_CHANGES + 1)):
            with self.assertRaisesRegex(ServiceError, f"between 1 and {MAX_PROPOSAL_CHANGES}"):
                normalize(changes, "ai-inferred")

    def test_advertised_schema_matches_enforcement(self):
        for method in (ModelService._propose_change, ModelService._update_proposal):
            self.assertEqual(input_schema(method)["properties"]["changes"]["maxItems"],
                             MAX_PROPOSAL_CHANGES)

    def test_invalid_operation_is_still_rejected(self):
        with self.assertRaises(ServiceError):
            normalize([{"op": "bypass_review"}], "ai-inferred")
