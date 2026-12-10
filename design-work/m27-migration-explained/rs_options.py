"""Scratch comparison of RS migration options with the actual SCL service (no canonical change)."""
import copy, hashlib, json, shutil, sys
from pathlib import Path
from scl.service import ModelService
from scl.approval import ReviewerApproval
from scl.bootstrap import shipped_metamodel
X = Path(sys.argv[1]); REV = "synthetic-scratch-reviewer (not the owner; disposable copy)"
out = {}
def fresh(name):
    d = X / name; shutil.rmtree(d, ignore_errors=True); shutil.copytree(X / "base", d); return d, ModelService(d, approval=ReviewerApproval())
def mm(root): return root / json.loads((root / "imk.json").read_text())["model"] / "metamodel.json"
def commit(svc, changes, title):
    rev = svc.execute("get_model_revision")["model_revision"]
    p = svc.execute("propose_change", title=title, changes=changes, expected_revision=rev, origin="human-authored", author="m27-scratch")
    d = p.get("data") or {}
    if p["status"] != "ok" or d.get("validation_status") != "valid":
        return {"proposed": p["status"], "validation": d.get("validation_status"), "findings": [(f["rule"], f.get("record_id"), f["message"][:120]) for f in (d.get("validation_findings") or p.get("findings") or [])][:4]}
    svc.execute("approve_change", proposal_id=d["proposal_id"], identity=REV, expected_revision=rev)
    c = svc.execute("commit_change", proposal_id=d["proposal_id"], expected_revision=rev)
    return {"committed": c["status"], "revision": (c.get("data") or {}).get("committed_revision"), "findings": [f["rule"] for f in c.get("findings") or []]}
def pinned_view(svc, realisation):
    r = svc.execute("get_record", record_id="foundation-relational-substrate", realisation=realisation)
    d = r.get("data") or {}; ctx = d.get("context") or {}
    return {"status": r["status"], "findings": [f["rule"] for f in r.get("findings") or []], "context_status": ctx.get("status"),
            "context_rule": ctx.get("rule"), "message": (ctx.get("message") or "")[:160], "revision": d.get("revision")}
inp = json.loads((X / "base/meta/iomr-inputs/rs/slice-01-assembled-review-input.json").read_text())

# 1. What pins resolve to today
root, svc = fresh("today")
links = [l for f in (root / "meta/iomr-model/relationships").glob("*.json") for l in json.loads(f.read_text()) if l.get("type") == "references"]
out["1_pins"] = {l["from"]: l.get("pin") for l in links}
out["1_views"] = {l["from"]: pinned_view(svc, l["from"]) for l in links}
out["1_validate"] = [f["rule"] for f in svc.execute("validate_model")["findings"]]
plan = svc.execute("plan_metamodel_migration")["data"].get("projection_patch") or {}
out["A_current_planner"] = {"change": bool(plan.get("change")), "findings": [(f["rule"], f.get("record_id")) for f in plan.get("findings", [])]}

# B. Adopt shipped 2.1.0 schema wholesale (scratch impact assessment only, not a governed route)
root, svc = fresh("shipped")
mm(root).write_bytes(shipped_metamodel("2.1.0"))
svc = ModelService(root, approval=ReviewerApproval())
out["B_validate"] = sorted({f["rule"] for f in svc.execute("validate_model")["findings"]})
out["B_views"] = {l["from"]: pinned_view(svc, l["from"]) for l in links}
p = svc.execute("propose_change", title="443 on shipped schema", changes=inp["changes"], expected_revision=svc.execute("get_model_revision")["model_revision"], author="m27-scratch")
out["B_input_443"] = {"status": p["status"], "validation": (p.get("data") or {}).get("validation_status"),
                      "findings": sorted({f["rule"] for f in ((p.get("data") or {}).get("validation_findings") or p.get("findings") or [])})}

# C. Ordinary reviewed change: unpin the four references, then the existing projection patch
root, svc = fresh("unpin")
changes = []
for l in links:
    plain = {k: v for k, v in l.items() if k != "pin"}
    plain["rationale"] = "Unpinned in scratch: the realisation references the foundation by stable identity (option C)."
    changes += [{"op": "remove_relationship", "id": l["id"],
                 "reason": "Scratch option C: replace the legacy pin with an unpinned stable-identity reference."},
                {"op": "add_relationship", "relationship": plain}]
out["C1_unpin"] = commit(svc, changes, "Scratch: unpin four realisation references")
svc = ModelService(root, approval=ReviewerApproval())
plan = svc.execute("plan_metamodel_migration")["data"].get("projection_patch") or {}
out["C2_planner"] = {"change": bool(plan.get("change")), "findings": [(f["rule"], f.get("record_id")) for f in plan.get("findings", [])]}
if plan.get("change"):
    out["C3_patch"] = commit(svc, [plan["change"]], "Scratch: governed projection patch")
    svc = ModelService(root, approval=ReviewerApproval())
    out["C3_validate"] = sorted({f["rule"] for f in svc.execute("validate_model")["findings"]})
    out["C3_views"] = {l["from"]: pinned_view(svc, l["from"]) for l in links}
    p = svc.execute("propose_change", title="443 after unpin+patch", changes=inp["changes"], expected_revision=svc.execute("get_model_revision")["model_revision"], author="m27-scratch")
    out["C4_input_443"] = {"status": p["status"], "validation": (p.get("data") or {}).get("validation_status"),
                           "findings": sorted({f["rule"] for f in ((p.get("data") or {}).get("validation_findings") or p.get("findings") or [])})[:8],
                           "proposal_revision": (p.get("data") or {}).get("proposal_revision")}
    hist = svc.execute("get_history")["data"]["entries"]
    out["C5_history_entries"] = hist.get("total")
print(json.dumps(out, indent=1, default=str))
