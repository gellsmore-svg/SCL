"""Federated intents (#65): consumer-owned contributions across independent models.

Four independently owned local models, no Git, every one using the same local
ids. A (the consumer) is contributed to by B and D; B is contributed to by C
and D, so D is reached by two paths; C is contributed to by A, which closes a
cycle. Each link is committed through its owner's own service and history.
"""

from __future__ import annotations

import hashlib
import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch
from datetime import datetime, timezone
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from federation_fixture import write_catalogue, write_model
from test_service import ROOT

from scl.service import ModelService

UTC = timezone.utc


def at(hour, minute=0):
    return datetime(2026, 12, 9, hour, minute, tzinfo=UTC)


def iso(moment):
    return moment.strftime("%Y-%m-%dT%H:%M:%SZ")


class Clock:
    now = at(9)

    def __call__(self):
        return self.now


def contribution(source, target="intent-core"):
    return {"op": "add_relationship", "relationship": {
        "type": "contributes_to", "from": source, "to": target,
        "rationale": "That independent purpose contributes to this purpose."}}


def fingerprint(root: Path) -> dict:
    return {str(p.relative_to(root)): hashlib.sha256(p.read_bytes()).hexdigest()
            for p in sorted(root.rglob("*")) if p.is_file()}


class FederationTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.base = Path(self.tmp.name)
        self.clock = Clock()
        self.roots = {}
        for name, model_id in (("a", "alpha"), ("b", "beta"), ("c", "gamma"), ("d", "delta")):
            self.roots[name] = self.base / name
            write_model(self.roots[name], model_id, f"Why {model_id} exists.")
        self.assertFalse(any((root / ".git").exists() for root in self.roots.values()))
        write_catalogue(self.roots["a"], {"beta": "../b", "gamma": "../c", "delta": "../d"})
        self.service = {name: ModelService(root, clock=self.clock) for name, root in self.roots.items()}

    def tearDown(self):
        for root in self.roots.values():
            if root.exists():
                os.chmod(root, 0o755)
        self.tmp.cleanup()

    def commit(self, name, changes, when, title="Change"):
        self.clock.now = when
        service = self.service[name]
        revision = service.execute("get_model_revision")["model_revision"]
        proposed = service.execute("propose_change", title=title, changes=changes, expected_revision=revision,
                                   origin="human-authored", author="test")
        self.assertEqual(proposed["data"]["validation_status"], "valid", proposed)
        pid = proposed["data"]["proposal_id"]
        service.execute("approve_change", proposal_id=pid, identity="test-reviewer", expected_revision=revision)
        done = service.execute("commit_change", proposal_id=pid, expected_revision=revision)
        self.assertEqual(done["status"], "ok", done)

    def findings(self, name, changes):
        service = self.service[name]
        revision = service.execute("get_model_revision")["model_revision"]
        proposed = service.execute("propose_change", title="Check", changes=changes, expected_revision=revision,
                                   origin="human-authored", author="test")
        self.assertEqual(proposed["status"], "ok", proposed)
        return {(f["rule"], f["record_id"]) for f in proposed["data"]["validation_findings"]}

    def link_all(self):
        self.commit("a", [contribution("beta::intent-core"), contribution("delta::intent-core")], at(10), "Alpha links")
        self.commit("b", [contribution("gamma::intent-core"), contribution("delta::intent-core")], at(10, 10), "Beta links")
        self.commit("c", [contribution("alpha::intent-core")], at(10, 20), "Gamma links back")
        self.clock.now = at(11)

    def collective(self, **params):
        result = self.service["a"].execute("resolve_collective", **params)
        self.assertEqual(result["status"], "ok", result)
        return result["data"], {node["id"]: node for node in result["data"]["nodes"]}

    def test_collective_view_deduplicates_the_diamond_and_terminates_the_cycle(self):
        self.link_all()
        data, nodes = self.collective()
        self.assertEqual(set(nodes), {"alpha::intent-core", "beta::intent-core", "gamma::intent-core", "delta::intent-core"})
        self.assertEqual(sorted(nodes["delta::intent-core"]["paths"]), [
            ["alpha::intent-core", "beta::intent-core", "delta::intent-core"],
            ["alpha::intent-core", "delta::intent-core"]])
        self.assertEqual(nodes["gamma::intent-core"]["paths"], [["alpha::intent-core", "beta::intent-core", "gamma::intent-core"]])
        # Same local id, four distinct qualified identities, each with its own meaning.
        self.assertEqual({nodes[key]["description"] for key in nodes if key != "alpha::intent-core"},
                         {"Why beta exists.", "Why gamma exists.", "Why delta exists."})
        # Derived reverse navigation; each edge has exactly one owner.
        self.assertEqual(sorted(nodes["alpha::intent-core"]["contributors"]), ["beta::intent-core", "delta::intent-core"])
        self.assertEqual(sorted(nodes["delta::intent-core"]["contributes_to"]), ["alpha::intent-core", "beta::intent-core"])
        owners = {(edge["owner"], edge["from"], edge["to"]) for edge in data["edges"]}
        self.assertIn(("beta", "delta::intent-core", "beta::intent-core"), owners)
        self.assertEqual(len(data["edges"]), len({(e["owner"], e["id"]) for e in data["edges"]}))
        # The contribution cycle terminates, is reported, and is not an error.
        self.assertEqual(data["cycles"], [["alpha::intent-core", "beta::intent-core", "gamma::intent-core", "alpha::intent-core"]])
        self.assertTrue(data["complete"], data["findings"])
        self.assertEqual(set(data["sources"]), {"beta", "gamma", "delta"})
        self.assertIn("not one global snapshot", data["note"])

    def test_suppliers_are_never_written_and_stand_alone(self):
        self.link_all()
        before = {name: fingerprint(self.roots[name]) for name in ("b", "c", "d")}
        self.collective()
        self.service["a"].execute("review_contributions")
        self.collective(as_of=iso(at(10, 15)))
        self.assertEqual({name: fingerprint(self.roots[name]) for name in ("b", "c", "d")}, before)
        # Each supplier is valid alone, with no consumer and no catalogue.
        shutil.rmtree(self.roots["a"])
        for name in ("b", "d"):
            self.assertEqual(self.service[name].execute("validate_model")["status"], "ok")

    def test_local_validity_is_independent_of_missing_suppliers(self):
        self.link_all()
        shutil.rmtree(self.roots["b"])
        self.assertEqual(self.service["a"].execute("validate_model")["status"], "ok")
        data, nodes = self.collective()
        self.assertEqual(nodes["beta::intent-core"]["status"], "missing")
        self.assertFalse(data["complete"])
        self.assertIn(("federation.missing", "beta::intent-core"), {(f["rule"], f.get("record")) for f in data["findings"]})
        self.assertNotIn("gamma::intent-core", nodes)

    def test_relocation_is_a_catalogue_change_only(self):
        self.link_all()
        links = (self.roots["a"] / "knowledge/relationships/links.json").read_bytes()
        _, before = self.collective()
        shutil.move(str(self.roots["d"]), str(self.base / "moved-delta"))
        _, broken = self.collective()
        self.assertEqual(broken["delta::intent-core"]["status"], "missing")
        write_catalogue(self.roots["a"], {"beta": "../b", "gamma": "../c", "delta": "../moved-delta"})
        _, after = self.collective()
        self.assertEqual(after["delta::intent-core"]["status"], "resolved")
        self.assertEqual({k: v["status"] for k, v in after.items()}, {k: v["status"] for k, v in before.items()})
        self.assertEqual((self.roots["a"] / "knowledge/relationships/links.json").read_bytes(), links)

    def test_wrong_identity_unlisted_and_denied_sources_are_explicit(self):
        self.link_all()
        write_catalogue(self.roots["a"], {"beta": "../b", "delta": "../c"})
        data, nodes = self.collective()
        self.assertEqual(nodes["delta::intent-core"]["status"], "identity-mismatch")
        self.assertEqual(nodes["gamma::intent-core"]["status"], "not-authorised")
        self.assertFalse(data["complete"])
        if os.geteuid() != 0:
            write_catalogue(self.roots["a"], {"beta": "../b", "gamma": "../c", "delta": "../d"})
            os.chmod(self.roots["d"], 0)
            try:
                _, denied = self.collective()
            finally:
                os.chmod(self.roots["d"], 0o755)
            self.assertIn(denied["delta::intent-core"]["status"], {"denied", "missing"})
            self.assertNotEqual(denied["delta::intent-core"]["status"], "resolved")

    def test_type_mismatch_and_retirement_are_reported_without_rebinding(self):
        self.commit("a", [contribution("beta::outcome-core", "intent-spare")], at(10), "Link to the wrong kind")
        self.commit("a", [contribution("delta::intent-core")], at(10, 5), "Link to delta")
        self.commit("d", [
            {"op": "add_record", "record": {"id": "intent-core-two", "type": "Intent", "name": "delta clearer purpose",
                                            "description": "Why delta exists, stated more clearly.", "status": "planned",
                                            "metadata": {"basis": "stated", "gaps": "Outcome to follow."}}},
        ], at(10, 30), "Successor purpose")
        self.commit("d", [{"op": "retire_record", "id": "intent-core", "superseded_by": "intent-core-two",
                           "reason": "Superseded by a clearer statement of purpose."},
                          {"op": "remove_relationship", "id": "outcome-core-delivers-intent-core",
                           "reason": "The outcome moves to the successor purpose."},
                          {"op": "add_relationship", "relationship": {"type": "delivers", "from": "outcome-core", "to": "intent-core-two",
                                                                      "rationale": "The outcome realises the successor purpose."}}],
                    at(10, 40), "Retire delta's original purpose")
        self.clock.now = at(11)
        links = (self.roots["a"] / "knowledge/relationships/links.json").read_bytes()
        _, nodes = self.collective()
        self.assertEqual(nodes["beta::outcome-core"]["status"], "type-mismatch")
        self.assertEqual(nodes["delta::intent-core"]["status"], "retired")
        self.assertIn("intent-core-two", nodes["delta::intent-core"]["message"])
        review = {row["from"]: row for row in self.service["a"].execute("review_contributions")["data"]["contributions"]}
        self.assertEqual((review["delta::intent-core"]["result"], review["delta::intent-core"]["review"]), ("retired", True))
        self.assertIn("intent-core-two", review["delta::intent-core"]["reason"])
        self.assertEqual(review["beta::outcome-core"]["result"], "unknown")
        self.assertEqual((self.roots["a"] / "knowledge/relationships/links.json").read_bytes(), links)

    def retire_delta_core(self, when):
        self.commit("d", [{"op": "retire_record", "id": "intent-core", "superseded_by": "intent-core-two",
                           "reason": "Superseded by a clearer statement of purpose."},
                          {"op": "remove_relationship", "id": "outcome-core-delivers-intent-core",
                           "reason": "The outcome moves to the successor purpose."},
                          {"op": "add_relationship", "relationship": {"type": "delivers", "from": "outcome-core", "to": "intent-core-two",
                                                                      "rationale": "The outcome realises the successor purpose."}}],
                    when, "Retire delta's original purpose")

    def test_another_suppliers_retirement_does_not_blind_a_cyclic_supplier_review(self):
        # Found by the #89 C federation rehearsal: beta links back into alpha,
        # so its collective graph re-enters alpha. Delta's retirement, reached
        # only through alpha's own contribution, made beta's review "unknown".
        self.commit("b", [contribution("alpha::intent-core")], at(9, 30), "Beta links back to alpha")
        self.commit("d", [{"op": "add_record", "record": {"id": "intent-core-two", "type": "Intent", "name": "delta clearer purpose",
                                                          "description": "Why delta exists, stated more clearly.", "status": "planned",
                                                          "metadata": {"basis": "stated", "gaps": "Outcome to follow."}}}],
                    at(9, 40), "Delta history begins")
        self.commit("a", [contribution("beta::intent-core"), contribution("delta::intent-core")], at(10), "Alpha links")
        self.retire_delta_core(at(10, 30))
        self.clock.now = at(11)
        rows = {r["from"]: r for r in self.service["a"].execute("review_contributions")["data"]["contributions"]}
        self.assertEqual(rows["delta::intent-core"]["result"], "retired")
        self.assertEqual(rows["beta::intent-core"]["result"], "unaffected", rows["beta::intent-core"].get("reason"))
        # A real change in beta's own scope is still seen.
        self.commit("b", [contribution("gamma::intent-core")], at(11, 10), "Beta gains a dependency")
        self.clock.now = at(11, 30)
        rows = {r["from"]: r for r in self.service["a"].execute("review_contributions")["data"]["contributions"]}
        self.assertEqual(rows["beta::intent-core"]["result"], "affected", rows["beta::intent-core"].get("reason"))

    def test_review_separates_unrelated_and_material_supplier_changes(self):
        # Beta's recorded history begins before alpha links to it, so its meaning at link time is known.
        self.commit("b", [{"op": "update_record", "id": "intent-spare", "patch": {"description": "Beta's second purpose."}}],
                    at(9, 30), "Beta history begins")
        self.commit("a", [contribution("beta::intent-core"), contribution("delta::intent-core")], at(10), "Alpha links")
        self.commit("b", [{"op": "update_record", "id": "intent-spare", "patch": {"description": "Beta's second purpose, reworded."}}],
                    at(11), "Unrelated beta edit")
        self.clock.now = at(11, 30)
        rows = {r["from"]: r for r in self.service["a"].execute("review_contributions")["data"]["contributions"]}
        self.assertEqual(rows["beta::intent-core"]["result"], "unaffected")
        self.assertEqual(rows["beta::intent-core"]["changed_fields"], [])
        self.assertEqual(rows["beta::intent-core"]["supplier_transactions_since"], 1)
        self.commit("b", [{"op": "update_record", "id": "intent-core", "patch": {"description": "Why beta exists, now narrower."}}],
                    at(12), "Material beta edit")
        self.clock.now = at(12, 30)
        rows = {r["from"]: r for r in self.service["a"].execute("review_contributions")["data"]["contributions"]}
        self.assertEqual((rows["beta::intent-core"]["result"], rows["beta::intent-core"]["changed_fields"]), ("affected", ["description"]))
        self.assertIn("intent-core", rows["beta::intent-core"]["local_dependants"] + [rows["beta::intent-core"]["to"]])
        # Delta has no recorded history, so its meaning when alpha linked to it is unknown, not assumed unchanged.
        self.assertEqual(rows["delta::intent-core"]["result"], "unknown")
        self.assertIn("not available", rows["delta::intent-core"]["reason"])
        # An explicit earlier comparison point works too.
        since = {r["from"]: r for r in self.service["a"].execute("review_contributions", since=iso(at(11, 30)))["data"]["contributions"]}
        self.assertEqual(since["beta::intent-core"]["result"], "affected")

    def test_export_preserves_external_identity_with_local_scope(self):
        from scl.baseline import verify_export

        self.commit("a", [contribution("beta::intent-core")], at(10))
        result = self.service["a"].execute("export_model")
        self.assertEqual(result["status"], "ok", result)
        document = result["data"]
        self.assertEqual(document["scope"]["coverage"], "local")
        self.assertEqual(document["scope"]["external_references"], ["beta::intent-core"])
        report = verify_export(document)
        self.assertTrue(report["verified"], report)
        self.assertIn("external references (local export)", report["not_checked"])

    def test_nested_intents_reach_nested_suppliers_at_the_selected_time(self):
        def refinement(child, parent):
            return {"op": "add_relationship", "relationship": {"type": "refines", "from": child, "to": parent,
                                                                "rationale": "The child purpose narrows the scope of the parent."}}

        self.commit("d", [{"op": "update_record", "id": "intent-core",
                           "patch": {"description": "Delta purpose before alpha links."}}], at(9))
        self.commit("b", [refinement("intent-spare", "intent-core")], at(9, 15))
        self.commit("a", [refinement("intent-spare", "intent-core"), contribution("beta::intent-core", "intent-spare")],
                    at(10))
        self.commit("b", [contribution("delta::intent-core", "intent-spare")], at(10, 30))
        self.clock.now = at(11)
        report, nodes = self.collective(intent="intent-core")
        expected = ["alpha::intent-core", "alpha::intent-spare", "beta::intent-core", "beta::intent-spare", "delta::intent-core"]
        self.assertEqual(nodes["delta::intent-core"]["paths"], [expected])
        self.assertEqual({edge["type"] for edge in report["edges"]}, {"contributes_to", "refines"})
        _, historical = self.collective(intent="intent-core", as_of=iso(at(10, 15)))
        self.assertNotIn("delta::intent-core", historical)
        bounds, limited = self.collective(intent="intent-core", max_nodes=2)
        self.assertEqual(len(limited), 2)
        self.assertFalse(bounds["complete"])
        rows = self.service["a"].execute("review_contributions")["data"]["contributions"]
        self.assertEqual((rows[0]["result"], rows[0]["changed_fields"]), ("affected", []), rows)
        self.assertEqual(rows[0]["supplier_then"]["time"]["observed_at"], rows[0]["supplier_now"]["time"]["observed_at"])

    def test_provider_change_during_read_and_symlink_are_unavailable(self):
        from scl.storage import JsonStorage

        self.commit("a", [contribution("beta::intent-core")], at(10))
        root = self.roots["b"]
        records = root / "knowledge/nodes/records.json"
        original = JsonStorage.load

        def replace_during_read(storage):
            loaded = original(storage)
            if storage.root == root:
                records.write_bytes(records.read_bytes() + b" ")
            return loaded

        with patch.object(JsonStorage, "load", replace_during_read):
            _, nodes = self.collective(intent="intent-core")
        self.assertEqual(nodes["beta::intent-core"]["status"], "unavailable")
        outside = self.base / "outside.json"
        records.rename(outside)
        records.symlink_to(outside)
        _, nodes = self.collective(intent="intent-core")
        self.assertEqual(nodes["beta::intent-core"]["status"], "unavailable")
        (self.roots["a"] / "federation.json").write_text('{"models":5}', encoding="utf-8")
        report, _ = self.collective(intent="intent-core")
        self.assertFalse(report["complete"])
        self.assertIn("federation.catalogue", {item["rule"] for item in report["findings"]})

    def test_dated_collective_view_uses_each_source_history_and_never_falls_back(self):
        self.link_all()
        self.commit("b", [{"op": "update_record", "id": "intent-core", "patch": {"description": "Why beta exists, now narrower."}}],
                    at(12), "Material beta edit")
        self.commit("a", [{"op": "remove_relationship", "id": "delta::intent-core-contributes_to-intent-core",
                           "reason": "Alpha no longer relies on delta directly."}], at(13), "Alpha drops delta")
        self.clock.now = at(14)
        then, then_nodes = self.collective(as_of=iso(at(11)))
        self.assertEqual(then_nodes["beta::intent-core"]["description"], "Why beta exists.")
        self.assertEqual(len(then_nodes["delta::intent-core"]["paths"]), 2)
        self.assertEqual(then["sources"]["beta"]["time"]["transaction"], 1)
        self.assertEqual(then["consumer_time"]["transaction"], 1)
        now, now_nodes = self.collective()
        self.assertEqual(now_nodes["beta::intent-core"]["description"], "Why beta exists, now narrower.")
        self.assertEqual(now_nodes["delta::intent-core"]["paths"], [["alpha::intent-core", "beta::intent-core", "delta::intent-core"]])
        self.assertEqual(now["sources"]["beta"]["time"]["transaction"], 2)
        # Delta has no recorded history at all, so a dated view says so instead of using now.
        self.assertEqual(then_nodes["delta::intent-core"]["status"], "unavailable")
        self.assertFalse(then["complete"])
        # Before gamma's history began, gamma is unavailable, not current.
        early, early_nodes = self.collective(as_of=iso(at(10, 15)))
        self.assertEqual(early_nodes["gamma::intent-core"]["status"], "unavailable")
        self.assertIn("begins at", early_nodes["gamma::intent-core"]["message"])

    def test_bounds_truncate_explicitly(self):
        self.link_all()
        data, nodes = self.collective(max_depth=1)
        self.assertIn("beta::intent-core", nodes)
        self.assertNotIn("gamma::intent-core", nodes)
        self.assertTrue(data["truncated"])
        self.assertFalse(data["complete"])
        self.assertEqual(self.service["a"].execute("resolve_collective", max_depth=0)["findings"][0]["rule"], "query.bounds")

    def test_structural_rules_for_contributions(self):
        self.assertIn(("rel.legality", "intent-spare-contributes_to-intent-core"),
                      self.findings("a", [contribution("intent-spare")]))
        self.assertIn(("rel.legality", "alpha::intent-core-contributes_to-intent-core"),
                      self.findings("a", [contribution("alpha::intent-core")]))
        self.assertIn(("rel.legality", "beta::intent-core-contributes_to-outcome-core"),
                      self.findings("a", [contribution("beta::intent-core", "outcome-core")]))
        self.commit("a", [contribution("beta::intent-core")], at(10))
        self.assertIn(("rel.identity", "beta::intent-core-contributes_to-intent-core"),
                      self.findings("a", [contribution("beta::intent-core")]))
        config = json.loads((self.roots["a"] / "imk.json").read_text())
        del config["model_id"]
        (self.roots["a"] / "imk.json").write_text(json.dumps(config))
        self.assertIn(("federation.identity", "beta::intent-core-contributes_to-intent-core"),
                      {(f["rule"], f["record_id"]) for f in self.service["a"].execute("validate_model")["findings"]})

    def test_contribution_is_not_local_coverage(self):
        self.commit("a", [{"op": "add_record", "record": {
            "id": "intent-joint", "type": "Intent", "name": "alpha joint purpose", "description": "A purpose others help with.",
            "status": "partial", "metadata": {"basis": "stated", "gaps": "Its own outcome is not yet known."}}},
            contribution("beta::intent-core", "intent-joint")], at(10))
        rows = {r["id"]: r for r in self.service["a"].execute("get_intent_coverage")["data"]["intents"]["items"]}
        self.assertEqual((rows["intent-joint"]["coverage"], rows["intent-joint"]["product_ready"]), ("none", False))
        silent = self.findings("a", [{"op": "update_record", "id": "intent-joint", "patch": {"status": "planned", "metadata": {"gaps": None}}}])
        self.assertIn(("trace.coverage", "intent-joint"), silent)

    def test_released_metamodel_has_no_contributions(self):
        for name in ("imk.json", "knowledge/metamodel.json"):
            path = self.roots["a"] / name
            document = json.loads(path.read_text())
            document["metamodelVersion" if name == "imk.json" else "version"] = "2.0.0"
            path.write_text(json.dumps(document))
        found = self.findings("a", [contribution("beta::intent-core")])
        self.assertTrue(any(rule == "rel.legality" for rule, _ in found), found)

    def test_open_proposals_resolve_only_when_named_and_are_never_written(self):
        extra = {"op": "add_record", "record": {
            "id": "intent-extra", "type": "Intent", "name": "beta extra purpose",
            "description": "A purpose that exists only in an open proposal.",
            "status": "partial", "metadata": {"basis": "stated", "gaps": "No outcome yet."}}}
        self.clock.now = at(10)
        beta = self.service["b"]
        revision_b = beta.execute("get_model_revision")["model_revision"]
        proposed_b = beta.execute("propose_change", title="Extra intent", changes=[extra], expected_revision=revision_b,
                                  origin="human-authored", author="test")
        self.assertEqual(proposed_b["status"], "ok", proposed_b)
        alpha = self.service["a"]
        revision_a = alpha.execute("get_model_revision")["model_revision"]
        proposed_a = alpha.execute("propose_change", title="Link the extra intent", changes=[contribution("beta::intent-extra")],
                                   expected_revision=revision_a, origin="human-authored", author="test")
        self.assertEqual(proposed_a["data"]["validation_status"], "valid", proposed_a)
        before = {name: fingerprint(self.roots[name]) for name in ("a", "b")}
        _hidden, hidden_nodes = self.collective()
        self.assertNotIn("beta::intent-extra", hidden_nodes)
        shown = alpha.execute("resolve_collective", proposal_id=proposed_a["data"]["proposal_id"],
                              supplier_proposals={"beta": proposed_b["data"]["proposal_id"]})
        self.assertEqual(shown["status"], "ok", shown)
        nodes = {node["id"]: node for node in shown["data"]["nodes"]}
        self.assertEqual(nodes["beta::intent-extra"]["status"], "resolved")
        self.assertEqual(nodes["beta::intent-extra"]["description"], "A purpose that exists only in an open proposal.")
        self.assertEqual(shown["data"]["sources"]["beta"]["time"]["proposal_id"], proposed_b["data"]["proposal_id"])
        self.assertTrue(shown["data"]["proposal"]["candidate_valid"])
        self.assertEqual({name: fingerprint(self.roots[name]) for name in ("a", "b")}, before)
        missing = alpha.execute("resolve_collective", proposal_id=proposed_a["data"]["proposal_id"])
        missing_nodes = {node["id"]: node for node in missing["data"]["nodes"]}
        self.assertEqual(missing_nodes["beta::intent-extra"]["status"], "absent")
        self.assertFalse(missing["data"]["complete"])
        dated = alpha.execute("resolve_collective", proposal_id=proposed_a["data"]["proposal_id"], as_of=iso(at(10)))
        self.assertEqual(dated["findings"][0]["rule"], "history.scope")
        self.clock.now = at(10, 30)
        revision_b = beta.execute("get_model_revision")["model_revision"]
        moved = beta.execute("propose_change", title="A later question", changes=[{"op": "add_question", "question": {
            "Question": "Does the extra purpose stay?", "Context": "A change that moves the live model on.",
            "Raised by": "test", "Date raised": "2026-12-09", "Status": "open", "Risk Level": "Low",
            "Owner": "test", "Blocks": "nothing", "Resolution": "unresolved", "Evidence": "none yet"}}],
            expected_revision=revision_b, origin="human-authored", author="test")
        self.assertEqual(moved["status"], "ok", moved)
        beta.execute("approve_change", proposal_id=moved["data"]["proposal_id"], identity="test-reviewer",
                     expected_revision=revision_b)
        self.assertEqual(beta.execute("commit_change", proposal_id=moved["data"]["proposal_id"],
                                      expected_revision=revision_b)["status"], "ok")
        stale = alpha.execute("resolve_collective", proposal_id=proposed_a["data"]["proposal_id"],
                              supplier_proposals={"beta": proposed_b["data"]["proposal_id"]})
        stale_nodes = {node["id"]: node for node in stale["data"]["nodes"]}
        self.assertEqual(stale_nodes["beta::intent-extra"]["status"], "unavailable")
        self.assertIn("base", stale_nodes["beta::intent-extra"]["message"])
        self.assertFalse(stale["data"]["complete"])
        unused = alpha.execute("resolve_collective", supplier_proposals={"delta": proposed_b["data"]["proposal_id"]})
        self.assertTrue(any(item["rule"] == "federation.overlay" and item.get("record") == "delta"
                            for item in unused["data"]["findings"]), unused["data"]["findings"])

    def test_cli_matches_the_service(self):
        self.link_all()
        service = self.service["a"].execute("resolve_collective")
        completed = subprocess.run([sys.executable, "-m", "scl", "api", "resolve_collective", "--json", "{}"], cwd=self.roots["a"],
                                   capture_output=True, text=True, check=False,
                                   env={"PYTHONPATH": str(ROOT / "src" / "tooling"), "PATH": "/usr/bin:/bin"})
        self.assertEqual(json.loads(completed.stdout)["data"]["nodes"], service["data"]["nodes"])


if __name__ == "__main__":
    unittest.main()
