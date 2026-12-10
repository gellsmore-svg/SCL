import json, sys
from pathlib import Path
from scl.storage import JsonStorage
from scl.metamodel_patch import _projection_patch
from scl.foundations import context_view
store = JsonStorage(Path(sys.argv[1])); before = store.load(); candidate, _ = _projection_patch(before)
for rz in sorted({l["from"] for l in before.relationships if l.get("type") == "references" and isinstance(l.get("pin"), dict)}):
    a, b = context_view(before, rz), context_view(candidate, rz)
    diff = sorted(k for k in set(a) | set(b) if a.get(k) != b.get(k))
    print(rz, "differs only in:", diff, "| local records:", len(a.get("local") or ()), "| status:", a.get("status"))
