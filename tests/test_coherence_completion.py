"""Fourth coherence review (#54, #49): one resolved view for every scoped read.

Each test states the counterexample from the review it closes. A green test is
evidence for this resolver contract only; it does not close OQ-003..OQ-007.
"""

from __future__ import annotations

import asyncio
import json
import subprocess
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import test_coherence_iteration as iteration
from test_service import ROOT

sys.path.insert(0, str(ROOT / "src" / "tooling"))
from scl.foundations import context_view
from scl.storage import JsonStorage, json_bytes

FOUNDATION = {"context": "foundation-shared", "kind": "foundation"}


def _requirement(record_id: str, description: str, authority: dict) -> dict:
    return {
        "id": record_id, "type": "Requirement", "name": record_id.replace("-", " ").title(),
        "description": description, "status": "planned",
        "metadata": {
            "basis": "stated",
            "acceptance": f"Given the context, {record_id} resolves to one body.",
            "authority": authority,
        },
    }


def _edge(kind: str, source: str, target: str, foundation: bool = False) -> dict:
    change = {"op": "add_relationship", "relationship": {
        "type": kind, "from": source, "to": target,
        "rationale": f"{source} {kind} {target} for the completion review.",
    }}
    if foundation:
        change["foundation_change"] = True
    return change


class CompletionTests(unittest.TestCase):
    setUp = iteration.IterationTests.setUp
    tearDown = iteration.IterationTests.tearDown
    commit = iteration.IterationTests.commit
    propose = iteration.IterationTests.propose
    repin = iteration.IterationTests.repin
    tree = iteration.IterationTests.tree
    write_revision = iteration.IterationTests.write_revision

    def view(self, realisation):
        return context_view(JsonStorage(self.root).load(), realisation)

    def pin_current(self, *realisations) -> str:
        """Mint a revision of the current foundation and pin each realisation to it."""
        changed = self.propose("Mint a foundation revision", [{
            "op": "update_record", "id": "foundation-shared", "foundation_change": True,
            "patch": {"description": "Canonical context referenced by each realisation (reviewed)."},
        }])
        after = self.commit(changed["data"]["proposal_id"])["data"]["foundation_revisions"]["after"]
        for realisation in realisations:
            self.repin(realisation, after)
        return after

    def scoped(self, operation, **params):
        return self.service.execute(operation, realisation="realisation-book", **params)

    # -- Slice B: membership comes from the local baseline -----------------

    def test_local_only_record_and_local_dependency_chain_are_members(self):
        self.pin_current("realisation-book")
        added = self.propose("Local chain authored after the pin", [
            {"op": "add_record", "record": _requirement(
                "requirement-book-chain", "A local-only book note.", {"context": "realisation-book", "kind": "realisation"})},
            _edge("specifies", "requirement-book-chain", "model-book"),
            _edge("depends_on", "requirement-book-chain", "requirement-book-local"),
        ])
        self.commit(added["data"]["proposal_id"])
        view = self.view("realisation-book")
        self.assertEqual(view["status"], "resolved")
        self.assertTrue(view["complete"])
        # chain -> book-local -> shared: the local transitive chain reaches the foundation.
        for member in ("requirement-book-chain", "requirement-book-local", "requirement-shared-meaning"):
            self.assertIn(member, view["ids"])
        got = self.scoped("get_record", record_id="requirement-book-chain")
        self.assertEqual(got["status"], "ok", got)
        self.assertEqual(got["data"]["record"]["description"], "A local-only book note.")
        self.assertTrue(got["data"]["context"]["complete"])
        found = self.scoped("find_records", query="local-only book note", limit=10)
        self.assertEqual([item["id"] for item in found["data"]["items"]], ["requirement-book-chain"])
        traced = self.scoped("get_trace", record_id="requirement-book-chain")
        self.assertIn("intent-book", {item["id"] for item in traced["data"]["records"]["items"]})
        dependants = self.scoped("get_dependants", record_id="requirement-shared-meaning")
        self.assertEqual(dependants["status"], "ok", dependants)
        self.assertIn("requirement-book-chain", dependants["data"]["items"])
        self.assertNotIn("requirement-research-local", dependants["data"]["items"])

    def test_local_edit_changes_local_revision_not_pinned_meaning(self):
        self.pin_current("realisation-book")
        before = self.scoped("find_records", limit=1)["data"]["context"]
        edited = self.propose("Local wording", [{
            "op": "update_record", "id": "requirement-book-local",
            "patch": {"description": "The book use shall keep its constraint explicit, reworded."},
        }])
        self.commit(edited["data"]["proposal_id"])
        after = self.scoped("find_records", limit=1)["data"]["context"]
        self.assertNotEqual(before["local_revision"], after["local_revision"])
        self.assertNotEqual(before["identity"], after["identity"])
        self.assertEqual(before["pins"], after["pins"])
        shared = self.scoped("get_record", record_id="requirement-shared-meaning")
        self.assertEqual(shared["data"]["revision"], before["pins"]["foundation-shared"])

    def test_wrong_foundation_pin_is_not_an_empty_resolved_slice(self):
        # A verified snapshot taken before foundation-other existed: valid digest, wrong foundation.
        before_other = self.pin_current("realisation-book")
        other = self.propose("Second foundation", [
            {"op": "add_record", "foundation_change": True, "record": {
                "id": "foundation-other", "type": "Foundation", "name": "Other context",
                "description": "A second foundation.", "status": "planned", "metadata": {"basis": "stated"},
            }},
        ])
        self.commit(other["data"]["proposal_id"])
        edge = {
            "type": "references", "from": "realisation-book", "to": "foundation-other",
            "rationale": "A pin whose snapshot does not hold this foundation.",
            "pin": {"revision": before_other, "compatibility": "exact"},
        }
        pinned = self.service.execute(
            "propose_change", title="Book pins the other foundation at a snapshot without it",
            changes=[{"op": "add_relationship", "relationship": edge}],
            expected_revision=self.service.execute("get_model_revision")["model_revision"],
            origin="human-authored", author="test",
        )
        self.assertEqual(pinned["data"]["validation_status"], "invalid", pinned)
        self.assertTrue(any(item["rule"] == "realisation.pin" for item in pinned["data"]["validation_findings"]))
        # Out of band, the scoped reads still refuse rather than report an empty resolved slice.
        links = self.root / "knowledge/relationships/links.json"
        relationships = json.loads(links.read_text(encoding="utf-8"))
        relationships.append({"id": "realisation-book-references-foundation-other", **edge})
        links.write_bytes(json_bytes(relationships))
        view = self.view("realisation-book")
        self.assertEqual((view["status"], view["rule"]), ("unresolved", "revision.foundation"))
        quiet = self.tree()
        for operation, params in (
            ("get_record", {"record_id": "requirement-shared-meaning"}),
            ("find_records", {"query": "shared"}),
            ("get_trace", {"record_id": "requirement-shared-meaning"}),
            ("get_dependants", {"record_id": "requirement-shared-meaning"}),
        ):
            result = self.scoped(operation, **params)
            self.assertEqual(result["findings"][0]["rule"], "revision.foundation", (operation, result))
            self.assertNotIn("record", result["data"])
            self.assertNotIn("items", result["data"])
        self.assertEqual(self.tree(), quiet)

    def test_missing_endpoint_content_is_incomplete_not_a_stub(self):
        self.pin_current("realisation-book")
        later = self.propose("Foundation record after the pin, consumed by the book", [
            {"op": "add_record", "foundation_change": True,
             "record": _requirement("requirement-after-pin", "Meaning added after the book pin.", FOUNDATION)},
            _edge("specifies", "requirement-after-pin", "model-shared", foundation=True),
            _edge("depends_on", "requirement-book-local", "requirement-after-pin"),
        ])
        self.commit(later["data"]["proposal_id"])
        for operation in ("get_record", "get_trace", "get_dependants"):
            result = self.scoped(operation, record_id="requirement-after-pin")
            self.assertEqual(result["findings"][0]["rule"], "revision.incomplete", (operation, result))
            self.assertNotIn("record", result["data"])
        found = self.scoped("find_records", query="after the book pin")
        self.assertEqual(found["data"]["items"], [])
        self.assertFalse(found["data"]["context"]["complete"])
        self.assertEqual(found["data"]["context"]["unavailable"], ["requirement-after-pin"])
        local = self.scoped("get_record", record_id="requirement-book-local")
        self.assertFalse(local["data"]["context"]["complete"])

    def test_historical_authority_wins_for_the_same_identity(self):
        pinned = self.pin_current("realisation-book")
        old = self.scoped("get_record", record_id="requirement-shared-meaning")["data"]["record"]
        moved = self.propose("Shared meaning moves to book and is renamed", [{
            "op": "update_record", "id": "requirement-shared-meaning", "foundation_change": True,
            "patch": {"name": "Book-owned meaning", "description": "Now authored by the book.",
                      "metadata": {"authority": {"context": "realisation-book", "kind": "realisation"}}},
        }])
        self.commit(moved["data"]["proposal_id"])
        got = self.scoped("get_record", record_id="requirement-shared-meaning")
        self.assertEqual(got["data"]["record"], old)
        self.assertEqual(got["data"]["revision"], pinned)
        found = self.scoped("find_records", query="requirement-shared-meaning")
        self.assertEqual([item["name"] for item in found["data"]["items"]], [old["name"]])
        self.assertEqual(self.scoped("find_records", query="Now authored by the book")["data"]["items"], [])
        traced = self.scoped("get_trace", record_id="requirement-shared-meaning")
        rows = {item["id"]: item for item in traced["data"]["records"]["items"]}
        self.assertEqual(rows["requirement-shared-meaning"], old)
        # The moved identity is not also counted as a book-local record.
        self.assertNotIn("requirement-shared-meaning", self.view("realisation-book")["local"])

    def test_find_get_trace_return_one_representation(self):
        self.pin_current("realisation-book")
        view = self.view("realisation-book")
        found = self.scoped("find_records", limit=100)["data"]
        identities = [item["id"] for item in found["items"]]
        self.assertEqual(sorted(identities), sorted(view["ids"]))
        for item in found["items"]:
            record = self.scoped("get_record", record_id=item["id"])["data"]["record"]
            self.assertEqual({key: record.get(key) for key in item}, item)
            traced = self.scoped("get_trace", record_id=item["id"])["data"]
            for row in traced["records"]["items"]:
                self.assertEqual(row, self.scoped("get_record", record_id=row["id"])["data"]["record"])
            self.assertEqual(traced["context"]["identity"], found["context"]["identity"])

    def test_scoped_reads_do_not_write_and_match_cli_and_mcp(self):
        self.pin_current("realisation-book")
        quiet = self.tree()
        calls = [
            ("find_records", {"query": "shared", "realisation": "realisation-book"}),
            ("get_dependants", {"record_id": "requirement-shared-meaning", "realisation": "realisation-book"}),
            ("get_trace", {"record_id": "requirement-book-local", "realisation": "realisation-book"}),
        ]
        expected = {name: self.service.execute(name, **params) for name, params in calls}
        for name, params in calls:
            completed = subprocess.run(
                [sys.executable, str(ROOT / "imk"), "--root", str(self.root), "api", name, "--json", json.dumps(params)],
                capture_output=True, text=True, check=False,
            )
            self.assertEqual(completed.returncode, 0, completed.stderr)
            self.assertEqual(json.loads(completed.stdout), expected[name])
        try:
            from mcp import Client
        except ImportError:
            Client = None
        if Client is not None:
            from scl.mcp_server import create_server

            async def run():
                async with Client(create_server(self.root)) as client:
                    for name, params in calls:
                        via = await client.call_tool("scl_" + name, params)
                        self.assertEqual(via.structured_content, expected[name])

            asyncio.run(run())
        self.assertEqual(self.tree(), quiet)

    # -- Slice B: classification evaluates each named view whole ----------

    def owned_revisions(self):
        """Shared meaning owned by scripture at A (research pin), narrative at B (book pin)."""
        owned = self.propose("Shared meaning owned by scripture", [
            _edge("owned_by", "requirement-shared-meaning", "domain-scripture", foundation=True),
        ])
        first = self.commit(owned["data"]["proposal_id"])["data"]["foundation_revisions"]["after"]
        self.repin("realisation-research", first)
        moved = self.propose("Shared meaning moves to narrative", [
            {"op": "remove_relationship", "id": "requirement-shared-meaning-owned_by-domain-scripture",
             "reason": "Ownership moves to the narrative domain.", "foundation_change": True},
            _edge("owned_by", "requirement-shared-meaning", "domain-narrative", foundation=True),
        ])
        second = self.commit(moved["data"]["proposal_id"])["data"]["foundation_revisions"]["after"]
        self.repin("realisation-book", second)
        return first, second

    def _classify(self, document):
        from scl.foundations import classification_findings
        return classification_findings(document, JsonStorage(self.root).load())

    @staticmethod
    def group(name, **scope):
        return {"id": f"review.{name}", "namespace": "review", "name": name,
                "labels": ["x"], "min": 0, "max": 1, **scope}

    def test_domain_movement_is_judged_inside_each_pin(self):
        self.owned_revisions()
        record = "requirement-shared-meaning"

        def rules(group):
            return [item.rule for item in self._classify({
                "groups": [group], "assignments": [{"group": group["id"], "record": record, "labels": ["x"]}],
            })]

        # Research sees scripture, book sees narrative; live is narrative.
        self.assertEqual(rules(self.group("a", domains=["domain-scripture"], realisations=["realisation-research"])), [])
        self.assertEqual(rules(self.group("b", domains=["domain-scripture"], realisations=["realisation-book"])),
                         ["classification.scope"])
        self.assertEqual(rules(self.group("c", domains=["domain-narrative"], realisations=["realisation-book"])), [])
        # Crossed AND: narrative is true only in book, membership asked only of research.
        self.assertEqual(rules(self.group("d", domains=["domain-narrative"], realisations=["realisation-research"])),
                         ["classification.scope"])
        # Without a realisation the live model decides.
        self.assertEqual(rules(self.group("e", domains=["domain-scripture"])), ["classification.scope"])
        self.assertEqual(rules(self.group("f", domains=["domain-narrative"])), [])
        # Order of named realisations does not change the union.
        for order in (["realisation-research", "realisation-book"], ["realisation-book", "realisation-research"]):
            self.assertEqual(rules(self.group("g", domains=["domain-scripture"], realisations=order)), [])
            self.assertEqual(rules(self.group("h", entity_types=["Decision"], domains=["domain-scripture"],
                                              realisations=order)), ["classification.scope"])

    def test_unresolved_named_view_never_certifies_the_group(self):
        self.owned_revisions()
        record = "requirement-shared-meaning"
        # Delivery is pinned to a name that does not resolve.
        mixed_miss = self.group("m", domains=["domain-narrative"], realisations=["realisation-research", "realisation-delivery"])
        findings = self._classify({"groups": [mixed_miss], "assignments": [
            {"group": mixed_miss["id"], "record": record, "labels": ["x"]}]})
        self.assertEqual([item.rule for item in findings], ["classification.context"])
        mixed_hit = self.group("n", domains=["domain-scripture"], realisations=["realisation-delivery", "realisation-research"])
        self.assertEqual(self._classify({"groups": [mixed_hit], "assignments": [
            {"group": mixed_hit["id"], "record": record, "labels": ["x"]}]}), [])
        required = {**self.group("r", realisations=["realisation-delivery"]), "min": 1}
        missing = self._classify({"groups": [required], "assignments": []})
        # Only the delivery view's own local records can be required; foundation meaning stays unknown.
        self.assertEqual({item.record_id for item in missing},
                         {node_id for node_id in self.view("realisation-delivery")["local"]})

    def test_historical_only_record_is_classified_in_its_view(self):
        added = self.propose("Foundation record the book consumes", [
            {"op": "add_record", "foundation_change": True,
             "record": _requirement("requirement-historical", "Held only by the pin later.", FOUNDATION)},
            _edge("specifies", "requirement-historical", "model-shared", foundation=True),
            _edge("depends_on", "requirement-book-local", "requirement-historical"),
        ])
        self.commit(added["data"]["proposal_id"])
        self.pin_current("realisation-book")
        nodes_path = self.root / "knowledge/nodes/records.json"
        links_path = self.root / "knowledge/relationships/links.json"
        nodes = [item for item in json.loads(nodes_path.read_text(encoding="utf-8")) if item["id"] != "requirement-historical"]
        # Only the foundation record and its own edges leave the live model;
        # the book's local depends_on edge is live local meaning and stays.
        links = [item for item in json.loads(links_path.read_text(encoding="utf-8"))
                 if item["from"] != "requirement-historical"]
        nodes_path.write_bytes(json_bytes(nodes))
        links_path.write_bytes(json_bytes(links))
        self.assertIn("requirement-historical", self.view("realisation-book")["ids"])
        scoped = self.group("s", entity_types=["Requirement"], realisations=["realisation-book"])
        live = self.group("t", entity_types=["Requirement"])
        assignment = {"record": "requirement-historical", "labels": ["x"]}
        self.assertEqual(self._classify({"groups": [scoped], "assignments": [{**assignment, "group": scoped["id"]}]}), [])
        self.assertEqual(
            [item.rule for item in self._classify({"groups": [live], "assignments": [{**assignment, "group": live["id"]}]})],
            ["classification.reference"],
        )
        required = {**scoped, "min": 1}
        missing = self._classify({"groups": [required], "assignments": []})
        self.assertIn("requirement-historical", {item.record_id for item in missing})


if __name__ == "__main__":
    unittest.main()
