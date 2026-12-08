"""Capture what a metamodel migration must preserve, for one SCL project root.

usage: observe.py ROOT OUT.json
Uses the SCL code of the checkout this script is pointed at via PYTHONPATH.
"""
import hashlib, json, sys
from pathlib import Path

root, out = Path(sys.argv[1]), Path(sys.argv[2])
sys.path.insert(0, str(root / "src/tooling"))
from scl.service import ModelService
from scl.model import load_model
from scl.export import generated_findings

def h(obj):
    return hashlib.sha256(json.dumps(obj, sort_keys=True).encode()).hexdigest()[:16]

s = ModelService(root)
call = lambda op, **kw: s.execute(op, **kw)
loaded = load_model(root)
records = {r["id"]: r for r in loaded.nodes}
rels = {r["id"]: r for r in loaded.relationships}
# the records with the deepest inline provenance are the history most at risk
deep = sorted(records, key=lambda i: -len(records[i].get("metadata", {}).get("provenance", [])))[:5]
obs = {
    "revision": call("get_model_revision")["model_revision"],
    "context": {k: call("get_context")["data"].get(k) for k in ("model_id", "metamodel_version", "metamodel")},
    "validate_model": (lambda r: (r["status"], r["data"].get("validation_status") if r.get("data") else None, len(r.get("findings", []))))(call("validate_model")),
    "record_count": len(records), "relationship_count": len(rels),
    "records_digest": h(records), "relationships_digest": h(rels),
    "record_digests": {i: h(r) for i, r in records.items()},
    "provenance_digest": h({i: r.get("metadata", {}).get("provenance") for i, r in records.items()}),
    "sources_digest": h(loaded.sources),
    "questions": (lambda r: (r["status"], h(r.get("data"))))(call("list_questions")),
    "generated_findings": [f.rule for f in generated_findings(root, loaded)],
    "classification": (lambda r: (r["status"], (r.get("data") or {}).get("validation_status")))(call("validate_classification")),
    "coverage": (lambda r: (r["status"], h((r.get("data") or {}).get("intents") or r.get("data"))))(call("get_intent_coverage")),
    "export": (lambda r: (r["status"], [f.get("rule") for f in r.get("findings", [])]))(call("export_model")),
    "deep_history": {},
}
for i in deep:
    hist = call("get_history", id=i)
    d = hist.get("data", {})
    prior = (d.get("entries") or {}).get("prior_authoring", {})
    obs["deep_history"][i] = {"inline_provenance": len(records[i]["metadata"].get("provenance", [])),
                              "status": hist["status"], "recorded": d.get("recorded"),
                              "prior_authoring_total": prior.get("total"), "findings": [f.get("rule") for f in hist.get("findings", [])]}
out.write_text(json.dumps(obs, indent=1, sort_keys=True))
print(json.dumps({k: v for k, v in obs.items() if k not in ("record_digests",)}, indent=1, sort_keys=True)[:4000])
