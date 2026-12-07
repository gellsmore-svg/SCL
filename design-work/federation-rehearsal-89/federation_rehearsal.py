"""#89 C: SCL federation on the real family shape, in scratch only.

NONCANONICAL. Each real product proposal is committed only in an isolated
scratch copy, reviewer "rehearsal-not-approval". The contributes_to links are
STRUCTURAL FIXTURE LINKS chosen mechanically (first root intents), not
contribution claims: Abigail's contribution matrix is Abigail's decision
(Abigail #3). Keturah and Milcah ids are placeholders for absent providers.
Nothing is pushed or written back to any product repository.

usage: federation_rehearsal.py SCL_CODE CONSUMER_EXPORTS SCL_21_COPY WORK OUT.json
"""
import hashlib, json, os, shutil, sys, time
from datetime import datetime, timezone
from pathlib import Path

code, exports, scl21, work, out = (Path(a) for a in sys.argv[1:6])
sys.path.insert(0, str(code / "src/tooling"))
os.environ.pop("SCL_ALLOWED_SIGNERS", None)
from scl.service import ModelService

REVIEWER = "rehearsal-not-approval"
SUPPLIERS = {"tirzah": "tirzah-semantic-engine", "ellensuly": "ellensuly", "mahalath": "mahalath",
             "deborah": "deborah", "scl": "scl"}
log = {}


def tree_digest(root):
    h = hashlib.sha256()
    for p in sorted(root.rglob("*")):
        if p.is_file() and ".scl/lock" not in p.as_posix():
            h.update(p.relative_to(root).as_posix().encode() + b"\0" + p.read_bytes())
    return h.hexdigest()[:16]


def commit(service, changes, title, origin="human-authored"):
    rev = service.execute("get_model_revision")["model_revision"]
    p = service.execute("propose_change", title=title, changes=changes, expected_revision=rev, origin=origin, author="fixture")
    data = p.get("data") or {}
    assert data.get("validation_status") == "valid", (title, p.get("findings"), data.get("validation_findings"))
    pid = data["proposal_id"]
    assert service.execute("approve_change", proposal_id=pid, identity=REVIEWER, expected_revision=rev)["status"] == "ok"
    c = service.execute("commit_change", proposal_id=pid, expected_revision=rev)
    assert c["status"] == "ok", (title, c)
    return pid


def commit_open(service, root):
    for path in sorted((root / ".scl/proposals").glob("*.json")):
        p = json.loads(path.read_text())
        if p["state"] != "proposed":
            continue
        rev = service.execute("get_model_revision")["model_revision"]
        assert service.execute("approve_change", proposal_id=p["id"], identity=REVIEWER, expected_revision=rev)["status"] == "ok"
        c = service.execute("commit_change", proposal_id=p["id"], expected_revision=rev)
        assert c["status"] == "ok", c
        return p["id"], len(p["changes"])


def root_intents(service, root):
    nodes = json.loads((root / "knowledge/nodes/records.json").read_text()) if (root / "knowledge/nodes/records.json").exists() else None
    loaded = service.storage.load()
    parents = {r["from"] for r in loaded.relationships if r["type"] == "refines"}
    return [n["id"] for n in loaded.nodes if n["type"] == "Intent" and n["id"] not in parents and n.get("status") != "retired"]


def contribution(source, target, why):
    return {"op": "add_relationship", "relationship": {"type": "contributes_to", "from": source, "to": target,
                                                       "rationale": "FIXTURE LINK, not a contribution claim: " + why}}


# -- 1. providers: real proposals committed in scratch -----------------------
if work.exists():
    shutil.rmtree(work)
work.mkdir()
services, roots = {}, {}
for name in ("abigail", *[n for n in SUPPLIERS if n != "scl"]):
    shutil.copytree(exports / name, work / name)
    roots[name] = work / name
    services[name] = ModelService(roots[name])
    pid, n = commit_open(services[name], roots[name])
    log.setdefault("committed_in_scratch", {})[name] = {"proposal": pid, "changes": n}
shutil.copytree(scl21, work / "scl")
roots["scl"], services["scl"] = work / "scl", ModelService(work / "scl")
(work / "milcah").mkdir()  # exists but unreadable: denied
log["roots"] = {n: root_intents(services[n], roots[n]) for n in roots}

# -- 2. consumer-owned catalogue and fixture links (Abigail) ------------------
catalogue = {"models": [{"model_id": mid, "provider": {"kind": "local-folder", "path": f"../{name}"}}
                        for name, mid in SUPPLIERS.items()]
             + [{"model_id": "keturah", "provider": {"kind": "local-folder", "path": "../keturah"}},
                {"model_id": "milcah", "provider": {"kind": "local-folder", "path": "../milcah"}}]}
(roots["abigail"] / "federation.json").write_text(json.dumps(catalogue, indent=2) + "\n")
a_roots = log["roots"]["abigail"]
a_service = services["abigail"]
loaded = a_service.storage.load()
a_intents = [n["id"] for n in loaded.nodes if n["type"] == "Intent"]
a_target, a_second = a_roots[0], next(i for i in a_intents if i != a_roots[0])
links = []
for name, mid in SUPPLIERS.items():
    links.append(contribution(f"{mid}::{log['roots'][name][0]}", a_target, f"first root intent of {mid}"))
# diamond: one supplier intent reaches Abigail through two local intents
links.append(contribution(f"tirzah-semantic-engine::{log['roots']['tirzah'][0]}", a_second, "second path for a shared descendant"))
links.append(contribution("keturah::intent-fixture-placeholder", a_target, "provider absent from disk"))
links.append(contribution("milcah::intent-fixture-placeholder", a_target, "provider present but unreadable"))
links.append(contribution("hoglah::intent-fixture-placeholder", a_target, "model not in the catalogue"))
commit(a_service, links, "Fixture contributions (not claims)")
log["fixture_links"] = len(links)

# cross-model cycle: Tirzah's copy links Abigail back into itself
(roots["tirzah"] / "federation.json").write_text(json.dumps(
    {"models": [{"model_id": "abigail", "provider": {"kind": "local-folder", "path": "../abigail"}}]}, indent=2) + "\n")
commit(services["tirzah"], [contribution(f"abigail::{a_target}", log["roots"]["tirzah"][0], "closes a cycle")],
       "Fixture cycle (not a claim)")

time.sleep(1.2)
t0 = datetime.now(timezone.utc).isoformat(timespec="seconds")
time.sleep(1.2)

# -- 3. a supplier retires the linked intent after t0 -------------------------
e_root = log["roots"]["ellensuly"][0]
e_loaded = services["ellensuly"].storage.load()
original = next(n for n in e_loaded.nodes if n["id"] == e_root)
successor = {"id": e_root + "-restated", "type": "Intent", "name": original["name"] + " (restated)",
             "description": original["description"], "status": "planned",
             "metadata": {"basis": "stated", "gaps": "Fixture successor; outcomes to follow.",
                          **{k: original["metadata"][k] for k in ("evidence",) if k in original["metadata"]}}}
commit(services["ellensuly"], [{"op": "add_record", "record": successor}], "Fixture successor intent")
commit(services["ellensuly"], [{"op": "retire_record", "id": e_root, "superseded_by": successor["id"],
                                "reason": "Fixture retirement to exercise review of a contribution."}],
       "Fixture retirement")

# -- 4. reads from the consumer; suppliers must not change --------------------
before = {n: tree_digest(roots[n]) for n in SUPPLIERS}
os.chmod(work / "milcah", 0)
try:
    def resolve(**kw):
        started = time.perf_counter()
        r = a_service.execute("resolve_collective", intent=a_target, max_nodes=5000, max_depth=64, **kw)
        elapsed = round(time.perf_counter() - started, 3)
        d = r.get("data") or {}
        nodes = d.get("nodes", {}).get("items", d.get("nodes", [])) if isinstance(d.get("nodes"), dict) else d.get("nodes", [])
        statuses = {}
        for node in nodes:
            statuses.setdefault(node.get("status"), []).append(node.get("id") or node.get("qualified_id"))
        return {"status": r["status"], "seconds": elapsed, "complete": d.get("complete"), "truncated": d.get("truncated"),
                "node_count": len(nodes), "edge_count": len(d.get("edges", []) if isinstance(d.get("edges"), list) else d.get("edges", {}).get("items", [])),
                "cycles": d.get("cycles"), "by_status": {k: (len(v), sorted(i for i in v if i)[:6]) for k, v in statuses.items()},
                "findings": [(f.get("rule"), f.get("message", "")[:120]) for f in r.get("findings", [])][:6],
                "keys": sorted(d)}
    log["collective_now"] = resolve()
    log["collective_at_t0"] = resolve(as_of=t0)
    review = a_service.execute("review_contributions")
    rows = (review.get("data") or {}).get("contributions", [])
    log["review"] = {"status": review["status"], "rows": [(r.get("from"), r.get("result"), r.get("review")) for r in rows]}
    log["abigail_validate"] = a_service.execute("validate_model")["status"]
    log["abigail_coverage_ready"] = sum(i["product_ready"] for i in a_service.execute("get_intent_coverage", limit=100)["data"]["intents"]["items"])
finally:
    os.chmod(work / "milcah", 0o755)
after = {n: tree_digest(roots[n]) for n in SUPPLIERS}
log["suppliers_unchanged_by_reads"] = before == after
log["t0"] = t0
out.write_text(json.dumps(log, indent=1, default=str))
print(json.dumps(log, indent=1, default=str))
