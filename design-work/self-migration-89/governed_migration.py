"""Rehearse the governed SCL self-migration on a copy, using one SCL code tree.

usage: governed_migration.py CODE_ROOT BASE_COPY WORK_DIR
"""
import json, os, shutil, subprocess, sys
from pathlib import Path

code, base, work = (Path(a) for a in sys.argv[1:4])
sys.path.insert(0, str(code / "src/tooling"))
os.environ.pop("SCL_ALLOWED_SIGNERS", None)
from scl.service import ModelService
from scl.governance import verify_transition
from scl.approval import ReviewerApproval

if work.exists():
    shutil.rmtree(work)
shutil.copytree(base, work)
s = ModelService(work)
rev = s.execute("get_model_revision")["model_revision"]
plan = s.execute("plan_metamodel_migration", target="2.1.0")["data"]
print("plan migration_change:", plan["migration_change"])
change = dict(plan["migration_change"], model_id="scl")
p = s.execute("propose_change", title="Migrate SCL's own model to metamodel 2.1.0", changes=[change],
              expected_revision=rev, origin="human-authored", author="rehearsal")
print("propose:", p["status"], p.get("findings"), (p.get("data") or {}).get("validation_status"),
      (p.get("data") or {}).get("validation_findings"))
pid = p["data"]["proposal_id"]
pv = s.execute("preview_change", proposal_id=pid, reviewer="scratch-rehearsal")
print("preview:", pv["status"], pv["data"].get("validation_status"), "files:", sorted((pv["data"].get("file_changes") or pv["data"].get("files") or {})) if isinstance(pv["data"].get("file_changes") or pv["data"].get("files"), (dict, list)) else "")
print("approve:", s.execute("approve_change", proposal_id=pid, identity="scratch-rehearsal", expected_revision=rev)["status"])
c = s.execute("commit_change", proposal_id=pid, expected_revision=rev)
print("commit:", c["status"], c.get("findings"))
ctx = s.execute("get_context")["data"]
print("after: model_id", ctx.get("model_id"), "version", ctx["metamodel"]["version"])
shipped = (code / "src/tooling/scl/metamodels/iomr-evolved-2.1.0.json").read_bytes()
print("metamodel.json == shipped 2.1.0:", (work / "meta/iomr-model/metamodel.json").read_bytes() == shipped)
print("imk.json:", {k: v for k, v in json.loads((work / "imk.json").read_text()).items() if k != "sources"})
print("history:", {k: s.execute("get_history")["data"][k] for k in ("recorded", "transactions", "verified", "problems")})
findings = verify_transition(base, work, ReviewerApproval())
print("TRUSTED REPLAY:", [(f.rule, f.message[:100]) for f in findings] or "accepted")
