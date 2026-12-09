"""Large proposals through the real service, end to end (M1, 9 December 2026).

The size tests in ``test_proposal_size`` only normalise change lists. These run a
1,000-operation proposal through propose, validate, update, preview, approve
and commit on a scratch model, with stale-revision, invalid-operation and
rollback controls. ``tests/large_proposal_benchmark.py`` measures 225 to 10,000.
"""

from __future__ import annotations

import sys
import unittest
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))

from large_proposal_benchmark import changes_for, run  # noqa: E402
from test_scl import mini_model  # noqa: E402

from scl.domain import dependants  # noqa: E402


def naive_dependants(loaded, ids):
    """The original traversal, kept as an executable specification."""
    seen, pending = set(ids), list(ids)
    while pending:
        current = pending.pop()
        neighbours = [r["from"] for r in loaded.relationships if r["to"] == current]
        neighbours += [
            n["id"]
            for n in loaded.nodes
            if any(current in s.get("binds", []) or current in (s.get("from"), s.get("to")) for s in n.get("steps", []))
        ]
        for rid in neighbours:
            if rid not in seen:
                seen.add(rid)
                pending.append(rid)
    return sorted(seen - set(ids))


class LargeProposalEndToEnd(unittest.TestCase):
    def test_thousand_operation_cycle_and_controls(self):
        result = run(1000)
        self.assertEqual(result["operations"], 1000)
        self.assertTrue(result["committed_revision"])
        self.assertEqual(result["controls"]["stale_revision"], ["revision.conflict"])
        self.assertEqual(result["controls"]["invalid_operation"], ["change.operation"])
        self.assertEqual(
            result["controls"]["rollback"],
            {"status": "error", "canonical_unchanged": True, "journal_cleared": True, "revision_unchanged": True},
        )

    def test_generator_sizes_are_exact(self):
        for count in (225, 1000, 5000, 10000):
            self.assertEqual(len(changes_for(count)), count)

    def test_indexed_dependants_equal_the_original_traversal(self):
        loaded = mini_model()
        for ids in ([n["id"]] for n in loaded.nodes):
            self.assertEqual(dependants(loaded, ids), naive_dependants(loaded, ids))
        everything = [n["id"] for n in loaded.nodes]
        self.assertEqual(dependants(loaded, everything[:3]), naive_dependants(loaded, everything[:3]))

    def test_indexed_dependants_match_on_a_model_with_steps(self):
        from scl.model import load_model

        loaded = load_model(HERE.parent)  # SCL's own model includes interaction steps
        self.assertTrue(any(n.get("steps") for n in loaded.nodes))
        for node in loaded.nodes:
            self.assertEqual(dependants(loaded, [node["id"]]), naive_dependants(loaded, [node["id"]]), node["id"])


if __name__ == "__main__":
    unittest.main()
