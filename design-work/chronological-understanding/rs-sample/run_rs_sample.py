"""Representative RS sample: evolving knowledge with current and dated reads (#62, step 4b).

Reads a Relational Substrate checkout (PR #24, `review/p3-metamodel-proving-ground`)
and never writes to it. Copies only what the model needs into a scratch
directory with no `.git`, then drives the real SCL service there with a fixed
clock. Every write in the scratch copy is approved under the identity
`scratch-demonstration`, which is not the author. Nothing here is an author
decision, and nothing is applied to RS.

Timeline (scratch times, UTC, 7 December 2026):
  13:00  explicit migration of the four legacy pins, using plan_pin_migration;
         the existing classification recorded through the service
  14:00  the Slice D candidate epistemic change set: uniform warrants,
         self-citations moved to attribution, unsupported warrants unresolved;
         claims and adoption unchanged
  15:00  SYNTHETIC demonstration edits, not author positions: a research-local
         wording edit, a linkage rationale edit, a book-only classification label

Usage: python run_rs_sample.py --rs PATH [--out report.json]
"""

from __future__ import annotations

import argparse
import json
import shutil
import sys
import tempfile
from datetime import datetime, timezone
from pathlib import Path

HERE = Path(__file__).resolve().parent
SCL = HERE.parents[2]
sys.path.insert(0, str(SCL / "src" / "tooling"))
from scl.service import ModelService  # noqa: E402

UTC = timezone.utc
CANDIDATE = SCL / "design-work" / "coherence-iteration-4" / "rs-pr24-candidate-changes.json"
SCHEMA = SCL / "src" / "schemas" / "iomr-metamodel-2.1.0.json"
REVIEWER = "scratch-demonstration"
SYNTHETIC = " [Synthetic scratch demonstration edit; not an author position.]"


def at(hour, minute=0):
    return datetime(2026, 12, 7, hour, minute, tzinfo=UTC)


def iso(moment):
    return moment.strftime("%Y-%m-%dT%H:%M:%SZ")


class Clock:
    now = at(12)

    def __call__(self):
        return self.now


def copy_model(rs: Path, scratch: Path) -> list[str]:
    config = json.loads((rs / "imk.json").read_text(encoding="utf-8"))
    wanted = ["imk.json", "classification.json", "TRACEABILITY.md", "meta", "revisions", ".scl/proposals", ".scl/receipts"]
    wanted += [source["path"] for source in config.get("sources", [])]
    wanted += [str(p.relative_to(rs)) for p in (rs / "docs").glob("REQUIREMENTS-*.md")]
    copied = []
    for relative in wanted:
        source = rs / relative
        target = scratch / relative
        if source.is_dir():
            shutil.copytree(source, target)
        elif source.is_file():
            target.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(source, target)
        else:
            continue
        copied.append(relative)
    return copied


class Sample:
    def __init__(self, root: Path):
        self.root = root
        self.clock = Clock()
        self.service = ModelService(root, clock=self.clock)

    def call(self, operation, **params):
        result = self.service.execute(operation, **params)
        if result["status"] != "ok":
            raise RuntimeError(f"{operation} failed: {json.dumps(result['findings'])[:800]}")
        return result["data"]

    def attempt(self, operation, **params):
        return self.service.execute(operation, **params)

    def commit(self, title, changes, when):
        self.clock.now = when
        revision = self.call("get_model_revision")["revision"]
        proposed = self.call("propose_change", title=title, changes=changes, expected_revision=revision,
                             origin="ai-inferred", author="scl-rs-sample")
        if proposed["validation_status"] != "valid":
            raise RuntimeError(f"{title}: {json.dumps(proposed['validation_findings'])[:800]}")
        self.call("approve_change", proposal_id=proposed["proposal_id"], identity=REVIEWER, expected_revision=revision)
        return self.call("commit_change", proposal_id=proposed["proposal_id"], expected_revision=revision)["transaction"]

    def record(self, record_id, realisation=None, as_of=None):
        params = {"record_id": record_id}
        if realisation:
            params["realisation"] = realisation
        if as_of:
            params["as_of"] = as_of
        return self.attempt("get_record", **params)


def epistemic(record):
    return (record.get("metadata") or {}).get("epistemic")


def context_summary(context):
    return {key: context.get(key) for key in ("status", "complete", "identity", "foundations", "local_revision", "unavailable", "sources")} | {
        "transaction": context["time"].get("transaction"), "mode": context["time"].get("mode")}


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--rs", required=True)
    parser.add_argument("--out")
    args = parser.parse_args()
    rs = Path(args.rs).resolve()
    report: dict = {"rs_checkout": {"path_name": rs.name}, "reviewer": REVIEWER}
    with tempfile.TemporaryDirectory() as tmp:
        root = Path(tmp) / "rs"
        report["copied"] = copy_model(rs, root)
        report["git_in_scratch"] = (root / ".git").exists()
        # Author decision 1 in RS, made here in scratch only: the shipped projection.
        metamodel_path = root / "meta" / "iomr-model" / "metamodel.json"
        metamodel = json.loads(metamodel_path.read_text(encoding="utf-8"))
        metamodel["semantic_projection"] = json.loads(SCHEMA.read_text(encoding="utf-8"))["semantic_projection"]
        metamodel_path.write_text(json.dumps(metamodel, indent=2) + "\n", encoding="utf-8")
        sample = Sample(root)
        pending = [p for p in (root / ".scl" / "proposals").glob("*.json") if json.loads(p.read_text())["state"] == "proposed"]
        report["pending_proposals_before"] = len(pending)

        # Before any recorded chronology: dated reads are unavailable, pins undated.
        sample.clock.now = at(12)
        plan = sample.call("plan_pin_migration")
        report["plan"] = {"history": plan["history"], "references": [
            {key: item[key] for key in ("realisation", "pin", "meaning", "recorded", "undated_reason")} | {"archive": item["archive"]["status"]}
            for item in plan["references"]]}
        report["dated_before_history"] = sample.record("proposition-runtime-order", as_of="2026-12-07")["findings"][0]

        # 13:00 explicit pin migration and classification recorded.
        changes = [change for item in plan["references"] for change in item["changes"]]
        report["t1"] = sample.commit("Migrate the four legacy pins explicitly (scratch)", changes, at(13))
        sample.clock.now = at(13, 5)
        current = sample.call("get_classification")
        sample.call("put_classification", document=current["document"], expected_classification_revision=current["revision"])

        # 14:00 Slice D candidate epistemic migration.
        report["t2"] = sample.commit("Uniform warrants and attribution (Slice D candidate, scratch)",
                                     json.loads(CANDIDATE.read_text(encoding="utf-8")), at(14))

        # 15:00 synthetic demonstration edits.
        research_local = sample.call("get_record", record_id="requirement-research-local")["record"]
        linkage = sample.call("get_record", record_id="linkage-primacy-runtime")["record"]
        relations = json.loads(json.dumps(linkage["metadata"]["relations"]))
        relations[0]["rationale"] = relations[0]["rationale"] + SYNTHETIC
        report["t3"] = sample.commit("Synthetic demonstration edits (scratch)", [
            {"op": "update_record", "id": "requirement-research-local",
             "patch": {"description": research_local["description"] + SYNTHETIC}},
            {"op": "update_record", "id": "linkage-primacy-runtime", "patch": {"metadata": {"relations": relations}}},
        ], at(15))
        sample.clock.now = at(15, 5)
        current = sample.call("get_classification")
        document = json.loads(json.dumps(current["document"]))
        for assignment in document["assignments"]:
            if assignment["group"] == "book.reading" and assignment["record"] == "proposition-relational-primacy":
                assignment["labels"] = ["book-adopted"]
        sample.call("put_classification", document=document, expected_classification_revision=current["revision"])
        sample.clock.now = at(16)

        before_epistemic, after_epistemic, before_synthetic = iso(at(13, 30)), iso(at(14, 30)), iso(at(14, 30))
        claim = "proposition-runtime-order"
        report["claim"] = {
            "id": claim,
            "as_of_13_30": epistemic(sample.call("get_record", record_id=claim, as_of=before_epistemic)["record"]),
            "current": epistemic(sample.call("get_record", record_id=claim)["record"]),
            "description_unchanged": sample.call("get_record", record_id=claim, as_of=before_epistemic)["record"]["description"]
            == sample.call("get_record", record_id=claim)["record"]["description"],
        }
        adoption = {}
        for record_id in ("proposition-created-world", "proposition-relational-primacy", "proposition-runtime-order",
                          "proposition-admissibility", "proposition-coherence-not-truth", "proposition-admissibility-created"):
            then = epistemic(sample.call("get_record", record_id=record_id, as_of=before_epistemic)["record"])
            now = epistemic(sample.call("get_record", record_id=record_id)["record"])
            adoption[record_id] = {"then": then.get("adoption"), "now": now.get("adoption"),
                                   "statement_type": [then.get("statement_type"), now.get("statement_type")],
                                   "warrant_kinds_now": [w["kind"] for w in now.get("warrants", [])],
                                   "attribution_now": len(now.get("attribution", []))}
        report["adoption_preserved"] = adoption

        contexts = {}
        for realisation in ("realisation-book", "realisation-research"):
            contexts[realisation] = {
                label: context_summary(sample.call("get_record", record_id="proposition-relational-primacy", realisation=realisation,
                                                   **({"as_of": when} if when else {}))["context"])
                for label, when in (("as_of_13_30", before_epistemic), ("as_of_14_30", before_synthetic), ("current", None))
            }
            contexts[realisation]["validate_current"] = sample.call("validate_model", realisation=realisation)["validation_status"]
            contexts[realisation]["validate_as_of_13_30"] = sample.call("validate_model", realisation=realisation, as_of=before_epistemic)["validation_status"]
        report["contexts"] = contexts
        report["classification"] = {
            label: {a["group"] + ":" + a["record"]: a["labels"]
                    for a in sample.call("get_classification", **({"as_of": when} if when else {}))["document"]["assignments"]
                    if a["record"] == "proposition-relational-primacy"}
            for label, when in (("as_of_14_30", after_epistemic), ("current", None))
        }
        report["classification_valid"] = {
            "as_of_14_30": sample.call("validate_classification", as_of=after_epistemic)["validation_status"],
            "current": sample.call("validate_classification")["validation_status"],
        }
        diff = sample.call("diff_history", from_as_of=before_epistemic, limit=100)
        report["diff_13_30_to_current"] = [(c["kind"], c["id"], c["change"]) for c in diff["changes"]["items"]]
        book_diff = sample.call("diff_history", from_as_of=after_epistemic, realisation="realisation-book", limit=100)
        report["book_diff_14_30_to_current"] = [(c["kind"], c["id"], c["change"]) for c in book_diff["changes"]["items"]]
        history = sample.call("get_history", limit=10)
        report["history"] = {"transactions": history["transactions"], "verified": history["verified"], "gaps": history["gaps"],
                             "begins": history["begins"]}
        report["pending_proposals_after"] = sum(
            1 for p in (root / ".scl" / "proposals").glob("*.json") if json.loads(p.read_text())["state"] == "proposed")
        report["linkage_surface"] = [entry.get("id") for entry in sample.call("validate_scopes")["linkage_surface"]]
    text = json.dumps(report, indent=2, sort_keys=True, default=list)
    if args.out:
        Path(args.out).write_text(text + "\n", encoding="utf-8")
    print(text)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
