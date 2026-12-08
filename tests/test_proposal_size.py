import unittest

from scl.contracts import ServiceError
from scl.domain import normalize


class ProposalSizeTests(unittest.TestCase):
    def test_225_change_replacement_preserves_the_complete_batch(self):
        changes = [
            {"op": "declare_source", "source": {"alias": f"source-{index}", "path": "README.md"}}
            for index in range(225)
        ]
        self.assertEqual(normalize(changes, "ai-inferred"), changes)

    def test_replacement_retains_a_finite_limit(self):
        with self.assertRaisesRegex(ServiceError, "between 1 and 256"):
            normalize([{"op": "declare_source"}] * 257, "ai-inferred")
