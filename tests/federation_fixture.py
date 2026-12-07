"""Small independently owned 2.1.0 models for federation tests. No Git.

Every model uses the same local ids (intent-core, outcome-core, ...), so a
collision across models would show. Each model is written as its initial
state; later changes go through that model's own service and chronology.
"""
from __future__ import annotations

import json
from pathlib import Path

SCHEMA = Path(__file__).resolve().parents[1] / "src" / "schemas" / "iomr-metamodel-2.1.0.json"
RATIONALE = "This relationship states the model's own structure."


def _record(rid, kind, name, description, **metadata_and_extra):
    extra = {k: metadata_and_extra.pop(k) for k in list(metadata_and_extra) if k in {"interaction", "status"}}
    metadata = {"basis": "stated", **metadata_and_extra}
    return {"id": rid, "type": kind, "name": name, "description": description, "status": extra.pop("status", "planned"),
            "metadata": metadata, **extra}


def _link(kind, source, target):
    return {"id": f"{source}-{kind}-{target}", "type": kind, "from": source, "to": target, "rationale": RATIONALE}


def write_model(root: Path, model_id: str, purpose: str) -> None:
    nodes = [
        _record("project-local", "Project", f"{model_id} product", f"The {model_id} product."),
        _record("actor-author", "Actor", "Author", "The person who maintains this model."),
        _record("system-model", "System", "Model service", "The service that holds this model."),
        _record("intent-core", "Intent", f"{model_id} core purpose", purpose),
        _record("outcome-core", "Outcome", f"{model_id} core realised", f"The {model_id} core purpose is observably realised.",
                measure=f"The {model_id} result can be inspected."),
        _record("model-core", "Model", f"{model_id} core interaction", f"The author works with {model_id}.", interaction=["human-system"]),
        _record("requirement-core", "Requirement", f"{model_id} core constraint", f"The {model_id} interaction shall stay explicit.",
                acceptance=f"Given {model_id}, its constraint is checked."),
        _record("intent-spare", "Intent", f"{model_id} spare purpose", f"A second {model_id} purpose, still being explored.",
                gaps="No outcome is claimed yet.", status="partial"),
    ]
    links = [
        _link("belongs_to", "intent-core", "project-local"),
        _link("belongs_to", "intent-spare", "project-local"),
        _link("delivers", "outcome-core", "intent-core"),
        _link("serves", "model-core", "outcome-core"),
        _link("specifies", "requirement-core", "model-core"),
        _link("involves", "model-core", "actor-author"),
        _link("involves", "model-core", "system-model"),
    ]
    files = {
        "imk.json": {"expect": [], "metamodel": "iomr-evolved", "metamodelVersion": "2.1.0", "model": "knowledge",
                     "model_id": model_id, "sources": []},
        "knowledge/metamodel.json": json.loads(SCHEMA.read_text(encoding="utf-8")),
        "knowledge/nodes/records.json": sorted(nodes, key=lambda n: n["id"]),
        "knowledge/relationships/links.json": sorted(links, key=lambda r: r["id"]),
    }
    for relative, value in files.items():
        path = root / relative
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps(value, indent=2) + "\n", encoding="utf-8")
    questions = root / "meta" / "open-questions.md"
    questions.parent.mkdir(parents=True, exist_ok=True)
    questions.write_text("# Open questions\n\nThis is the only independent list. Refer to a question by its ID.\n", encoding="utf-8")


def write_catalogue(root: Path, entries: dict[str, str]) -> None:
    document = {"models": [{"model_id": model_id, "provider": {"kind": "local-folder", "path": path}}
                           for model_id, path in sorted(entries.items())]}
    (root / "federation.json").write_text(json.dumps(document, indent=2) + "\n", encoding="utf-8")
