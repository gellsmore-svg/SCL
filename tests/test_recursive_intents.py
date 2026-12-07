"""Recursive intentionality (#64) in the 2.1.0 candidate.

Acceptance (requirement-refines-discipline-enforced as amended,
requirement-intent-recursive-outcome-coverage): four or more nested Intents
and a multi-parent Intent with one identity validate without depth findings;
self, mutual and longer cycles are rejected; other layers keep their limits
and vector discipline; a parent may be covered directly, by subordinate
Intents or both, without a redundant parent Outcome; an uncovered leaf is
invalid unless it declares its gap, and a declared gap is representable but
not product-ready; coverage is read by date; 2.0.0 is unchanged.
"""

from __future__ import annotations

import json
import subprocess
import sys
import tempfile
import unittest
from datetime import datetime, timezone
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from coherent_fixture import write_project
from test_service import ROOT

from scl.service import ModelService

UTC = timezone.utc
AUTHORITY = {"context": "realisation-research", "kind": "realisation"}
RATIONALE = "The child states a more specific purpose of its parent."


def at(hour, minute=0):
    return datetime(2026, 12, 8, hour, minute, tzinfo=UTC)


class Clock:
    now = at(9)

    def __call__(self):
        return self.now


def intent(slug, gaps=None):
    metadata = {"basis": "stated", "authority": AUTHORITY}
    if gaps:
        metadata["gaps"] = gaps
    return {"op": "add_record", "record": {
        "id": f"intent-{slug}", "type": "Intent", "name": f"{slug.replace('-', ' ').capitalize()} purpose",
        "description": f"Why the {slug} purpose exists.", "status": "partial" if gaps else "planned", "metadata": metadata}}


def refines(child, parent):
    return {"op": "add_relationship", "relationship": {
        "type": "refines", "from": f"intent-{child}", "to": f"intent-{parent}", "rationale": RATIONALE}}


def realised(slug):
    """A direct Outcome for intent-<slug>, with its Model and Requirement."""
    base = {"basis": "stated", "authority": AUTHORITY}
    return [
        {"op": "add_record", "record": {"id": f"outcome-{slug}", "type": "Outcome", "name": f"{slug} realised",
                                        "description": f"The {slug} purpose is observably realised.", "status": "planned",
                                        "metadata": {**base, "measure": f"The {slug} result can be inspected."}}},
        {"op": "add_record", "record": {"id": f"model-{slug}", "type": "Model", "name": f"{slug} interaction",
                                        "description": f"The author realises {slug} through the model.", "status": "planned",
                                        "interaction": ["human-system"], "metadata": base}},
        {"op": "add_record", "record": {"id": f"requirement-{slug}", "type": "Requirement", "name": f"{slug} constraint",
                                        "description": f"The {slug} interaction shall keep its constraint explicit.",
                                        "status": "planned", "metadata": {**base, "acceptance": f"Given {slug}, it is checked."}}},
        {"op": "add_relationship", "relationship": {"type": "delivers", "from": f"outcome-{slug}", "to": f"intent-{slug}",
                                                    "rationale": "This outcome realises the purpose directly."}},
        {"op": "add_relationship", "relationship": {"type": "serves", "from": f"model-{slug}", "to": f"outcome-{slug}",
                                                    "rationale": "This interaction produces the outcome."}},
        {"op": "add_relationship", "relationship": {"type": "specifies", "from": f"requirement-{slug}", "to": f"model-{slug}",
                                                    "rationale": "This requirement constrains the interaction."}},
        {"op": "add_relationship", "relationship": {"type": "involves", "from": f"model-{slug}", "to": "actor-author",
                                                    "rationale": "The author takes part in the interaction."}},
        {"op": "add_relationship", "relationship": {"type": "involves", "from": f"model-{slug}", "to": "system-model",
                                                    "rationale": "The model service takes part in the interaction."}},
    ]


def belongs(slug):
    return {"op": "add_relationship", "relationship": {"type": "belongs_to", "from": f"intent-{slug}", "to": "project-example",
                                                       "rationale": "The purpose belongs to the example project."}}


class RecursiveIntentTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name) / "project"
        write_project(self.root)
        self.clock = Clock()
        self.service = ModelService(self.root, clock=self.clock)

    def tearDown(self):
        self.tmp.cleanup()

    def propose(self, changes, title="Intent graph"):
        revision = self.service.execute("get_model_revision")["model_revision"]
        result = self.service.execute("propose_change", title=title, changes=changes, expected_revision=revision,
                                      origin="human-authored", author="test")
        self.assertEqual(result["status"], "ok", result)
        return result["data"]

    def commit(self, changes, when, title="Intent graph"):
        self.clock.now = when
        proposed = self.propose(changes, title)
        self.assertEqual(proposed["validation_status"], "valid", proposed["validation_findings"])
        revision = self.service.execute("get_model_revision")["model_revision"]
        self.service.execute("approve_change", proposal_id=proposed["proposal_id"], identity="test-reviewer", expected_revision=revision)
        done = self.service.execute("commit_change", proposal_id=proposed["proposal_id"], expected_revision=revision)
        self.assertEqual(done["status"], "ok", done)

    def rules(self, changes):
        return {(f["rule"], f["record_id"]) for f in self.propose(changes)["validation_findings"]}

    def coverage(self, **params):
        result = self.service.execute("get_intent_coverage", limit=100, **params)
        self.assertEqual(result["status"], "ok", result)
        return {row["id"]: row for row in result["data"]["intents"]["items"]}, result["data"]

    def graph(self):
        """purpose <- strategy <- capability <- feature <- task (five levels), a diamond under 'capability'
        (left and right both refined by 'joint'), a direct outcome on 'strategy' and on the leaves."""
        changes = [intent(slug) for slug in ("purpose", "strategy", "capability", "feature", "task", "left", "right", "joint")]
        changes += [belongs("purpose"), refines("strategy", "purpose"), refines("capability", "strategy"),
                    refines("feature", "capability"), refines("task", "feature"),
                    refines("left", "capability"), refines("right", "capability"),
                    refines("joint", "left"), refines("joint", "right")]
        for slug in ("strategy", "task", "joint"):
            changes += realised(slug)
        self.commit(changes, at(10), "Five-level intent graph with a diamond")

    def test_deep_multi_parent_graph_is_valid_with_one_identity(self):
        self.graph()
        records = json.loads((self.root / "knowledge/nodes/records.json").read_text())
        self.assertEqual(sum(1 for r in records if r["id"] == "intent-joint"), 1)
        rows, data = self.coverage()
        self.assertEqual(data["cycles"], [])
        self.assertEqual(rows["intent-joint"]["parents"], ["intent-left", "intent-right"])
        # No redundant parent outcome is needed: purpose is covered through its descendants only.
        self.assertEqual((rows["intent-purpose"]["coverage"], rows["intent-purpose"]["direct_outcomes"]), ("descendant", []))
        self.assertEqual(rows["intent-strategy"]["coverage"], "both")
        # The diamond's outcome is counted once, reached through the one shared Intent.
        self.assertEqual(rows["intent-capability"]["descendant_outcomes"]["outcome-joint"], ["intent-joint"])
        self.assertEqual(rows["intent-purpose"]["uncovered_leaves"], [])
        self.assertTrue(rows["intent-purpose"]["product_ready"])
        self.assertIn("intent coverage readiness", data["note"])

    def test_uncovered_leaf_is_invalid_and_a_declared_gap_is_discovery_not_readiness(self):
        self.graph()
        silent = self.rules([intent("orphan-leaf"), refines("orphan-leaf", "feature")])
        self.assertIn(("trace.coverage", "intent-orphan-leaf"), silent)
        self.commit([intent("open-question", gaps="Outcomes not yet understood; discovery continues."),
                     refines("open-question", "feature")], at(11), "Record an open purpose in discovery")
        rows, _ = self.coverage()
        self.assertEqual(rows["intent-open-question"]["coverage"], "none")
        self.assertEqual(rows["intent-feature"]["declared_gaps"], {"intent-open-question": "Outcomes not yet understood; discovery continues."})
        # Its sibling is covered, but the branch is still not product-ready.
        self.assertEqual(rows["intent-feature"]["coverage"], "descendant")
        self.assertFalse(rows["intent-feature"]["product_ready"])
        self.assertFalse(rows["intent-purpose"]["product_ready"])
        self.assertTrue(rows["intent-left"]["product_ready"])
        # A discovery Intent with no parent and no outcome is also representable.
        self.commit([intent("new-idea", gaps="A purpose under exploration; no outcome is claimed."), belongs("new-idea")],
                    at(11, 30), "Record a standalone purpose in discovery")
        rows, _ = self.coverage(intent="intent-new-idea")
        self.assertEqual(list(rows), ["intent-new-idea"])
        self.assertFalse(rows["intent-new-idea"]["product_ready"])

    def test_cycles_are_rejected_at_any_length(self):
        self.graph()
        self.assertIn(("refines.cycle", "intent-task"), self.rules([refines("task", "task")]))
        mutual = self.rules([refines("strategy", "capability")])
        self.assertTrue(any(rule == "refines.cycle" for rule, _ in mutual), mutual)
        long = self.propose([refines("purpose", "task")])["validation_findings"]
        cycle = next(f for f in long if f["rule"] == "refines.cycle")
        for member in ("intent-purpose", "intent-strategy", "intent-capability", "intent-feature", "intent-task"):
            self.assertIn(member, cycle["message"])
        self.assertFalse(any(f["rule"] == "refines.discipline" for f in long), long)

    def test_other_layers_keep_their_limits_and_vector_discipline(self):
        self.graph()
        outcomes = []
        for slug in ("o1", "o2", "o3", "o4"):
            outcomes.append({"op": "add_record", "record": {
                "id": f"outcome-{slug}", "type": "Outcome", "name": f"{slug} result", "description": f"The {slug} result.",
                "status": "planned", "metadata": {"basis": "stated", "authority": AUTHORITY, "measure": f"{slug} is measured."}}})
        edges = [{"op": "add_relationship", "relationship": {"type": "refines", "from": f"outcome-{a}", "to": f"outcome-{b}",
                                                            "rationale": "A finer outcome of the parent outcome."}}
                 for a, b in (("o2", "o1"), ("o3", "o2"), ("o4", "o3"))]
        found = self.rules(outcomes + edges)
        self.assertIn(("refines.discipline", "outcome-o4"), found)
        vector = self.rules([{"op": "update_record", "id": "outcome-strategy", "patch": {"metadata": {"measurement": "vector"}}},
                             {"op": "add_relationship", "relationship": {"type": "refines", "from": "outcome-task", "to": "outcome-strategy",
                                                                         "rationale": "A finer outcome of the parent outcome."}}])
        self.assertTrue(any(rule == "refines.discipline" for rule, _ in vector), vector)

    def test_duplicate_refinement_is_not_a_second_relationship(self):
        self.graph()
        self.assertIn(("rel.identity", "intent-task-refines-intent-feature"), self.rules([refines("task", "feature")]))

    def test_coverage_reads_the_recorded_graph_after_moves_and_retirement(self):
        self.graph()
        # Moving the task leaves 'feature' without coverage, so the same change must declare that gap.
        move = [{"op": "remove_relationship", "id": "intent-task-refines-intent-feature",
                 "reason": "The task now serves a different, more specific purpose."}, refines("task", "left")]
        self.assertIn(("trace.coverage", "intent-feature"), self.rules(move))
        self.commit(move + [{"op": "update_record", "id": "intent-feature", "patch": {
            "status": "partial", "metadata": {"gaps": "No current refinement or outcome after the task moved."}}}],
                    at(12), "Move the task under left")
        self.commit([intent("feature-two"), refines("feature-two", "capability")] + realised("feature-two"), at(12, 30),
                    "Add a successor feature")
        self.commit([{"op": "retire_record", "id": "intent-feature", "superseded_by": "intent-feature-two",
                      "reason": "The feature purpose is superseded by a clearer one."}], at(13), "Retire the feature")
        self.clock.now = at(14)
        before, then = self.coverage(as_of="2026-12-08T11:00:00Z")
        self.assertEqual(before["intent-feature"]["children"], ["intent-task"])
        self.assertEqual(then["time"]["transaction"], 1)
        moved, _ = self.coverage(as_of="2026-12-08T12:15:00Z")
        self.assertEqual(moved["intent-left"]["children"], ["intent-joint", "intent-task"])
        self.assertEqual((moved["intent-feature"]["leaf"], moved["intent-feature"]["product_ready"]), (True, False))
        self.assertIn("intent-feature", moved["intent-capability"]["declared_gaps"])
        now, _ = self.coverage()
        self.assertNotIn("intent-feature", now)
        self.assertIn("intent-feature-two", now["intent-capability"]["children"])
        retired = self.service.execute("get_intent_coverage", intent="intent-feature")
        self.assertEqual(retired["findings"][0]["rule"], "record.retired")
        self.assertEqual(self.service.execute("get_intent_coverage", intent="intent-feature",
                                              as_of="2026-12-08T11:00:00Z")["status"], "ok")
        absent = self.service.execute("get_intent_coverage", intent="intent-feature-two", as_of="2026-12-08T11:00:00Z")
        self.assertEqual(absent["findings"][0]["rule"], "history.absent")

    def test_coverage_readiness_needs_active_traceability_on_every_branch(self):
        from copy import deepcopy
        from scl.intents import intent_coverage
        from scl.storage import JsonStorage

        self.commit([intent("review-root"), belongs("review-root"), intent("review-left"), intent("review-right"),
                     refines("review-left", "review-root"), refines("review-right", "review-root"),
                     *realised("review-left"), *realised("review-right")], at(10))
        loaded = JsonStorage(self.root).load()

        def readiness(model):
            report = intent_coverage(model, "intent-review-root")
            return next(row for row in report["intents"] if row["id"] == "intent-review-root")

        self.assertTrue(readiness(loaded)["product_ready"])
        for prefix in ("outcome", "model", "requirement"):
            with self.subTest(retired=prefix):
                changed = deepcopy(loaded)
                changed.by_id[f"{prefix}-review-right"]["status"] = "retired"
                row = readiness(changed)
                self.assertFalse(row["product_ready"])
                self.assertEqual(row["coverage"], "descendant")
        changed = deepcopy(loaded)
        changed.nodes.append({"id": "model-alternative", "type": "Model", "status": "planned"})
        changed.relationships.append({"type": "serves", "from": "model-alternative", "to": "outcome-review-right"})
        self.assertEqual(readiness(changed)["untraced_outcomes"], ["outcome-review-right"])

    def test_a_deep_wide_graph_is_checked_without_walking_every_path(self):
        import time
        from scl.intents import intent_coverage
        from scl.model import structural_findings
        from scl.storage import JsonStorage

        loaded = JsonStorage(self.root).load()
        levels = 40
        nodes, rels = [], []
        for level in range(levels):
            for side in ("a", "b"):
                nodes.append({"id": f"intent-l{level}{side}", "type": "Intent", "name": f"Level {level} {side}",
                              "description": f"Purpose {level}{side}.", "status": "planned",
                              "metadata": {"basis": "stated", "authority": AUTHORITY}})
                if level:
                    for parent in ("a", "b"):
                        rels.append({"id": f"intent-l{level}{side}-refines-intent-l{level - 1}{parent}", "type": "refines",
                                     "from": f"intent-l{level}{side}", "to": f"intent-l{level - 1}{parent}", "rationale": RATIONALE})
        for side in ("a", "b"):
            nodes[-1 if side == "b" else -2]["metadata"]["gaps"] = "Leaf purpose still being explored."
            nodes[-1 if side == "b" else -2]["status"] = "partial"
        loaded.nodes += nodes
        loaded.relationships += rels + [{"id": "intent-l0a-belongs_to-project-example", "type": "belongs_to", "from": "intent-l0a",
                                         "to": "project-example", "rationale": RATIONALE},
                                        {"id": "intent-l0b-belongs_to-project-example", "type": "belongs_to", "from": "intent-l0b",
                                         "to": "project-example", "rationale": RATIONALE}]
        started = time.perf_counter()
        findings = [f for f in structural_findings(loaded) if f.record_id.startswith("intent-l")]
        report = intent_coverage(loaded, "intent-l0a")
        self.assertLess(time.perf_counter() - started, 10.0)
        self.assertEqual(findings, [])
        row = next(r for r in report["intents"] if r["id"] == "intent-l0a")
        self.assertEqual(len(row["declared_gaps"]), 2)
        self.assertFalse(row["product_ready"])

    def test_cli_matches_the_service(self):
        self.graph()
        service = self.service.execute("get_intent_coverage", intent="intent-capability")
        completed = subprocess.run([sys.executable, "-m", "scl", "api", "get_intent_coverage", "--json",
                                    json.dumps({"intent": "intent-capability"})], cwd=self.root, capture_output=True,
                                   text=True, check=False, env={"PYTHONPATH": str(ROOT / "src" / "tooling"), "PATH": "/usr/bin:/bin"})
        cli = json.loads(completed.stdout)
        self.assertEqual(cli["data"]["intents"], service["data"]["intents"])


class ReleasedBehaviourTests(unittest.TestCase):
    """2.0.0 keeps the two-level limit and direct Intent coverage."""

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name) / "project"
        write_project(self.root)
        for name in ("imk.json", "knowledge/metamodel.json"):
            path = self.root / name
            document = json.loads(path.read_text())
            document["metamodelVersion" if name == "imk.json" else "version"] = "2.0.0"
            path.write_text(json.dumps(document, indent=2) + "\n")
        self.service = ModelService(self.root)

    def tearDown(self):
        self.tmp.cleanup()

    def test_two_zero_zero_is_unchanged(self):
        from scl.model import structural_findings
        from scl.storage import JsonStorage

        loaded = JsonStorage(self.root).load()
        nodes = [n for n in loaded.nodes if n["type"] not in {"Foundation", "Realisation", "Domain", "Linkage", "Proposition"}]
        ids = {n["id"] for n in nodes}
        loaded.nodes = nodes + [
            {"id": f"intent-l{level}", "type": "Intent", "name": f"Level {level}", "description": f"Purpose at level {level}.",
             "status": "planned", "metadata": {"basis": "stated"}} for level in range(1, 5)]
        loaded.relationships = [r for r in loaded.relationships if r["from"] in ids and r["to"] in ids] + [
            {"id": f"intent-l{c}-refines-intent-l{c - 1}", "type": "refines", "from": f"intent-l{c}", "to": f"intent-l{c - 1}",
             "rationale": RATIONALE} for c in range(2, 5)]
        rules = {(f.rule, f.record_id) for f in structural_findings(loaded)}
        self.assertIn(("refines.discipline", "intent-l4"), rules)
        self.assertIn(("trace.coverage", "intent-l1"), rules)
        self.assertFalse(any(rule == "refines.cycle" for rule, _ in rules))

    def test_framework_self_model_still_validates(self):
        completed = subprocess.run(["./imk", "validate", "--strict"], cwd=ROOT, capture_output=True, text=True, check=False)
        self.assertIn("VALID", completed.stdout + completed.stderr)


if __name__ == "__main__":
    unittest.main()
