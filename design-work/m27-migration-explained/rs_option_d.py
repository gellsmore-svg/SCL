import json, shutil, sys
from pathlib import Path
from scl.service import ModelService
from scl.approval import ReviewerApproval
from scl.governance import verify_transition
X = Path(sys.argv[1]); REV = "synthetic-scratch-reviewer (not the owner; disposable copy)"; out = {}
d = X / "option-d"; shutil.rmtree(d, ignore_errors=True); shutil.copytree(X / "base", d)
svc = ModelService(d, approval=ReviewerApproval())
def views(s):
    out = {}
    for rz in ("realisation-book", "realisation-research", "realisation-verification", "realisation-delivery"):
        r = s.execute("get_record", record_id="foundation-relational-substrate", realisation=rz)
        out[rz] = (r["status"], [f["rule"] for f in r.get("findings") or []])
    return out
before = views(svc); base_rev = svc.execute("get_model_revision")["model_revision"]
plan = svc.execute("plan_metamodel_migration")["data"]["projection_patch"]
out["planner"] = {"change": plan.get("change"), "unresolvable_pins": plan.get("unresolvable_pins"), "findings": plan.get("findings")}
if plan.get("change"):
    p = svc.execute("propose_change", title="Scratch: projection patch (option D)", changes=[plan["change"]], expected_revision=base_rev, origin="human-authored", author="m27-scratch")
    pid = p["data"]["proposal_id"]
    out["preview"] = svc.execute("preview_change", proposal_id=pid, reviewer=REV)["data"]["validation_status"]
    svc.execute("approve_change", proposal_id=pid, identity=REV, expected_revision=base_rev)
    c = svc.execute("commit_change", proposal_id=pid, expected_revision=base_rev)
    out["commit"] = (c["status"], (c.get("data") or {}).get("committed_revision"))
    svc = ModelService(d, approval=ReviewerApproval())
    out["validate_after"] = sorted({f["rule"] for f in svc.execute("validate_model")["findings"]})
    out["views_unchanged"] = views(svc) == before
    out["views"] = views(svc)
    out["replay"] = [(f.rule, f.message[:100]) for f in verify_transition(X / "base", d, ReviewerApproval())]
    hand = X / "option-d-hand"; shutil.rmtree(hand, ignore_errors=True); shutil.copytree(X / "base", hand)
    mm = json.loads((d / "imk.json").read_text())["model"] + "/metamodel.json"
    (hand / mm).write_bytes((d / mm).read_bytes())
    out["hand_edit_rejected"] = bool(verify_transition(X / "base", hand, ReviewerApproval()))
    inp = json.loads((X / "base/meta/iomr-inputs/rs/slice-01-assembled-review-input.json").read_text())
    p = svc.execute("propose_change", title="443 on option D", changes=inp["changes"], expected_revision=svc.execute("get_model_revision")["model_revision"], author="m27-scratch")
    dd = p.get("data") or {}
    out["input_443"] = {"status": p["status"], "validation": dd.get("validation_status"), "proposal_revision": dd.get("proposal_revision"),
                        "findings": sorted({f["rule"] for f in dd.get("validation_findings") or p.get("findings") or []})}
print(json.dumps(out, indent=1, default=str))
