"""Optional validated model export for product consumers (#62, step 4).

An export is a baseline a product consumer asks for explicitly. Ordinary
authoring, current reads and dated reads never create one. It is portable
JSON: the records and relationships of the whole model, or of one
realisation's context, at a resolved current or recorded time; the full
metamodel that interprets them; the identity and digest of cited sources
(and, on request, their bytes); the resolved time and context; and the
validation result. It carries no creation time, so the same request on the
same history gives the same bytes. Its digest covers everything else.

`verify_export` and `ExportedModel` let a consumer check and read an export
with no project checkout and no Git.
"""
from __future__ import annotations

import base64
import hashlib
import json
import tempfile
from pathlib import Path

FORMAT = "scl-model-export-v1"


def _canonical(value) -> bytes:
    return json.dumps(value, sort_keys=True, separators=(",", ":"), ensure_ascii=False).encode()


def export_digest(document: dict) -> str:
    return hashlib.sha256(_canonical({k: v for k, v in document.items() if k != "digest"})).hexdigest()


def build_export(loaded, time: dict, view: dict | None, source_status: dict, include_sources: bool) -> dict:
    from scl.foundations import _public_time, view_metadata

    if view is None:
        records = sorted((node for node in loaded.nodes if isinstance(node, dict)), key=lambda item: item["id"])
        relationships = sorted((rel for rel in loaded.relationships if isinstance(rel, dict)), key=lambda item: item["id"])
        scope = {"kind": "model"}
    else:
        records = [view["bodies"][key] for key in sorted(view["ids"])]
        relationships = sorted((rel for rel in view["edges"] if rel.get("from") in view["ids"]),
                               key=lambda item: str(item.get("id")))
        scope = {"kind": "realisation", "realisation": view["realisation"], "selection": view["selection"]}
    cited = sorted(source_status)
    sources = []
    for source in sorted(loaded.sources, key=lambda item: item.get("alias", "")):
        if view is not None and source.get("alias") not in cited:
            continue
        entry = {key: source.get(key) for key in ("alias", "path", "ref")}
        entry.update(source_status.get(source.get("alias"), {}))
        if include_sources and entry.get("bytes_available"):
            entry["content_base64"] = base64.b64encode((loaded.root / source["path"]).read_bytes()).decode()
        entry.pop("bytes_available", None)
        sources.append(entry)
    metamodel = loaded.metamodel if isinstance(loaded.metamodel, dict) else {}
    document = {
        "format": FORMAT,
        "scope": scope,
        "time": _public_time(time),
        "interpretation": {"name": metamodel.get("name"), "version": metamodel.get("version"),
                           "digest": hashlib.sha256(_canonical(metamodel)).hexdigest(), "metamodel": metamodel},
        "records": records,
        "relationships": relationships,
        "sources": sources,
        "validation": {"status": "valid", "complete": True, "findings": []},
    }
    if view is not None:
        document["context"] = view_metadata(view)
    document["digest"] = export_digest(document)
    return document


def verify_export(document) -> dict:
    """Check an export without its project: digest, shape, recorded validity, and
    for a whole-model export a structural re-validation (source anchors only
    when the export carries the source bytes)."""
    from scl.model import Loaded, structural_findings

    problems: list[str] = []
    not_checked: list[str] = []
    if not isinstance(document, dict) or document.get("format") != FORMAT:
        return {"verified": False, "problems": ["not an SCL model export"], "not_checked": []}
    if document.get("digest") != export_digest(document):
        problems.append("digest does not match the content")
    validation = document.get("validation") or {}
    if validation.get("status") != "valid" or validation.get("complete") is not True:
        problems.append("the export does not record a complete, valid model")
    records = document.get("records")
    if not isinstance(records, list) or any(not isinstance(item, dict) or not isinstance(item.get("id"), str) for item in records):
        problems.append("records are not a list of identified records")
        records = []
    ids = [item["id"] for item in records]
    if len(ids) != len(set(ids)):
        problems.append("record ids repeat")
    if document.get("scope", {}).get("kind") == "model" and not problems:
        with tempfile.TemporaryDirectory() as scratch:
            root = Path(scratch)
            sources = document.get("sources") or []
            restored = all("content_base64" in source for source in sources)
            for source in sources:
                if "content_base64" in source:
                    target = root / source["path"]
                    target.parent.mkdir(parents=True, exist_ok=True)
                    target.write_bytes(base64.b64decode(source["content_base64"]))
            loaded = Loaded(root=root, nodes=records, relationships=document.get("relationships") or [],
                            sources=[{k: s.get(k) for k in ("alias", "path", "ref")} for s in sources],
                            metamodel=document["interpretation"]["metamodel"])
            findings = structural_findings(loaded)
            if not restored:
                # Only findings that need the absent bytes are excused; a
                # malformed citation or an unknown alias is still an error.
                needs_bytes = ("cited file does not exist", "line anchor ", "anchor not found in ")
                findings = [f for f in findings if not (f.rule == "ref.evidence" and f.message.startswith(needs_bytes))]
                if sources:
                    not_checked.append("source anchors (source bytes not in the export)")
            problems += [f"{f.rule}: {f.message} ({f.record_id})" for f in findings]
    elif document.get("scope", {}).get("kind") == "realisation":
        not_checked.append("whole-model structure (a context export is a partial graph, validated as conforming when exported)")
    return {"verified": not problems, "problems": problems, "not_checked": not_checked}


class ExportedModel:
    """Read records from a verified export. Refuses one that does not verify."""

    def __init__(self, document: dict):
        report = verify_export(document)
        if not report["verified"]:
            raise ValueError("Export does not verify: " + "; ".join(report["problems"]))
        self.document = document
        self.report = report
        self.records = {item["id"]: item for item in document["records"]}

    @classmethod
    def load(cls, path: Path) -> "ExportedModel":
        return cls(json.loads(Path(path).read_text(encoding="utf-8")))

    def get_record(self, record_id: str) -> dict | None:
        return self.records.get(record_id)

    def identity(self) -> dict:
        document = self.document
        return {"digest": document["digest"], "scope": document["scope"], "time": document["time"],
                "interpretation": {k: v for k, v in document["interpretation"].items() if k != "metamodel"}}
