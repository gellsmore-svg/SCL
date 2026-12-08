"""#89 C: run current SCL against real consumer candidates, read-only.

Each candidate is a `git archive` of the PR's remote head in a scratch dir, so
no product checkout or remote is written.
usage: prove_consumers.py SCL_ROOT OUT_DIR
"""
import collections, json, subprocess, sys
from pathlib import Path

scl, out = Path(sys.argv[1]), Path(sys.argv[2])
sys.path.insert(0, str(scl / "src/tooling"))
from scl.service import ModelService

HOME = Path.home()
CANDIDATES = [  # (name, local clone, PR, branch)
    ("abigail", HOME / "domains/Abigail", 1, "design/initial-product-iomr"),
    ("tirzah", HOME / "domains/Tirzah", 88, "design/semantic-engine-iomr"),
    ("ellensuly", HOME / "ellensuly", 9, "design/risk-coherence-iomr"),
    ("mahalath", HOME / "domains/Mahalath", 29, "design/product-iomr"),
    ("deborah", HOME / "domains/Deborah", 23, "design/product-iomr"),
]


def export(name, repo, branch):
    head = subprocess.run(["git", "-C", repo, "rev-parse", f"origin/{branch}"], capture_output=True, text=True, check=True).stdout.strip()
    target = out / name
    subprocess.run(["rm", "-rf", target], check=True)
    target.mkdir(parents=True)
    archive = subprocess.run(["git", "-c", "core.autocrlf=false", "-C", repo, "archive", head], capture_output=True, check=True).stdout
    subprocess.run(["tar", "-x", "-C", target], input=archive, check=True)
    return head, target


def rules(response):
    data = response.get("data") or {}
    found = (response.get("findings") or []) + (data.get("validation_findings") or [])
    return collections.Counter(f.get("rule") for f in found)


def coverage(service, **kw):
    rows, offset = [], 0
    while True:
        r = service.execute("get_intent_coverage", offset=offset, limit=100, **kw)
        if r["status"] != "ok":
            return {"error": dict(rules(r)), "message": (r.get("findings") or [{}])[0].get("message", "")[:160]}
        page = r["data"]["intents"]
        rows += page["items"]
        offset += len(page["items"])
        if not page["items"] or offset >= page.get("total", offset):
            break
    blockers = collections.Counter(b["kind"] for row in rows for b in row["blockers"])
    return {"intents": len(rows), "traceable": sum(r["traceable"] for r in rows),
            "product_ready": sum(r["product_ready"] for r in rows), "blocker_kinds": dict(blockers),
            "cycles": len(r["data"]["cycles"]), "proposal": r["data"].get("proposal")}


report = {}
for name, repo, pr, branch in CANDIDATES:
    head, root = export(name, repo, branch)
    s = ModelService(root)
    ctx = s.execute("get_context")
    row = {"pr": pr, "branch": branch, "head": head[:10]}
    if ctx["status"] != "ok":
        row["context_error"] = dict(rules(ctx))
        report[name] = row
        continue
    d = ctx["data"]
    row.update(model_id=d.get("model_id"), metamodel=d["metamodel"]["version"], revision=s.revision[:12])
    vm = s.execute("validate_model")
    row["validate_model"] = {"status": vm["status"], "rules": dict(rules(vm))}
    qs, offset = [], 0
    while True:
        q = s.execute("list_questions", offset=offset, limit=100)
        page = ((q.get("data") or {}).get("questions") or {})
        qs += page.get("items", [])
        if not page.get("next_offset"):
            break
        offset = page["next_offset"]
    row["questions"] = {"status": q["status"], "count": len(qs),
                        "by_status": dict(collections.Counter(x.get("Status") for x in qs))}
    row["coverage_current"] = coverage(s)
    proposals = []
    for path in sorted((root / ".scl/proposals").glob("*.json")) if (root / ".scl/proposals").is_dir() else []:
        p = json.loads(path.read_text())
        if p.get("state") not in {"proposed", "approved"}:
            continue
        v = s.execute("validate_proposal", proposal_id=p["id"])
        vd = v.get("data") or {}
        proposals.append({"id": p["id"], "state": p["state"], "changes": len(p["changes"]),
                          "base_is_live": p["base_revision"] == s.revision,
                          "validation": vd.get("validation_status") or v["status"], "rules": dict(rules(v)),
                          "coverage_with_proposal": coverage(s, proposal_id=p["id"])})
    row["open_proposals"] = proposals
    report[name] = row

(out / "report.json").write_text(json.dumps(report, indent=1))
print(json.dumps(report, indent=1))
