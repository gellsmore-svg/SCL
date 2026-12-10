"""Read-only diagnosis: which RS pins/findings would block the patch beyond the first refusal. Writes nothing."""
import json, sys
from pathlib import Path
from scl.storage import JsonStorage
from scl.metamodel_patch import _projection_patch
from scl.foundations import context_view
from scl.domain import candidate_findings
root = Path(sys.argv[1])
store = JsonStorage(root)
before = store.load()
candidate, change = _projection_patch(before)
pins = [l for l in before.relationships if l.get("type") == "references" and isinstance(l.get("pin"), dict)]
report = {"change_preview": {k: change[k] for k in ("base_sha256", "candidate_sha256", "foundations")}, "pins": []}
for link in pins:
    rz = link["from"]
    try:
        same = context_view(before, rz) == context_view(candidate, rz)
        err = None
    except Exception as exc:
        same, err = None, f"{type(exc).__name__}: {exc}"
    report["pins"].append({"realisation": rz, "compatibility": link["pin"]["compatibility"],
                           "context_unchanged_by_projection": same, "error": err})
report["candidate_findings"] = [(f.rule, f.record_id, f.message[:160]) for f in candidate_findings(candidate)]
print(json.dumps(report, indent=1))
