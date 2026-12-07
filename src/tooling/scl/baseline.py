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
with no project checkout and no Git. An export is untrusted, inert data:
nothing in it is evaluated, imported, installed, dispatched or fetched, and
text that looks like code stays text (#70). "Verified" means structural and
content integrity only. The digest is not a signature: it says nothing about
who made the export or whether to trust it.
"""
from __future__ import annotations

import base64
import binascii
import hashlib
import json
import re
import tempfile
from pathlib import Path

FORMAT = "scl-model-export-v1"
INTEGRITY = ("Structural and content integrity of inert JSON data only; not authenticity, trust or authorship. "
             "The digest is not a signature.")
MAX_DOCUMENT_BYTES = 64 * 1024 * 1024
MAX_SOURCE_BYTES = 32 * 1024 * 1024
MAX_ITEMS = 250_000
TOKEN = re.compile(r"[a-zA-Z0-9][a-zA-Z0-9_.:-]{0,511}")
SHA256 = re.compile(r"[0-9a-f]{64}")



def _canonical(value) -> bytes:
    return json.dumps(value, sort_keys=True, separators=(",", ":"), ensure_ascii=False).encode()


def export_digest(document: dict) -> str:
    return hashlib.sha256(_canonical({k: v for k, v in document.items() if k != "digest"})).hexdigest()


def build_export(loaded, time: dict, view: dict | None, source_status: dict, include_sources: bool) -> dict:
    from scl.foundations import _public_time, context_identity, view_metadata

    from scl.model import CONTRIBUTES, qualified

    if view is None:
        records = sorted((node for node in loaded.nodes if isinstance(node, dict)), key=lambda item: item["id"])
        relationships = sorted((rel for rel in loaded.relationships if isinstance(rel, dict)), key=lambda item: item["id"])
        scope = {"kind": "model"}
    else:
        selected = dict(view["bodies"])
        selected.setdefault(view["realisation"], loaded.by_id[view["realisation"]])
        records = [selected[key] for key in sorted(selected)]
        relationships = sorted((rel for rel in view["edges"] if rel.get("to") in selected and
                                 (rel.get("from") in selected or
                                  (rel.get("type") == CONTRIBUTES and qualified(rel.get("from"))))),
                               key=lambda item: str(item.get("id")))
        scope = {"kind": "realisation", "realisation": view["realisation"], "selection": view["selection"]}
    scope["coverage"] = "local"
    if loaded.model_identity:
        scope["model_id"] = loaded.model_identity
    external = sorted({rel["from"] for rel in relationships if rel.get("type") == CONTRIBUTES})
    if external:
        scope["external_references"] = external
    cited = sorted(source_status)
    sources = []
    for source in sorted(loaded.sources, key=lambda item: item.get("alias", "")):
        if view is not None and source.get("alias") not in cited:
            continue
        entry = {key: source.get(key) for key in ("alias", "path", "ref")}
        status = source_status.get(source.get("alias"), {})
        entry.update({key: value for key, value in status.items() if key != "bytes"})
        if include_sources and "bytes" in status:
            if len(status["bytes"]) > MAX_SOURCE_BYTES:
                from scl.contracts import ServiceError

                raise ServiceError("export.size", "A selected source exceeds the portable source size limit.", source["alias"])
            entry["content_base64"] = base64.b64encode(status["bytes"]).decode("ascii")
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
        identities = {source["alias"]: {k: source[k] for k in ("path", "sha256")} for source in sources}
        document["context"] = view_metadata(view) | {
            "identity": context_identity(loaded, view["realisation"], view["selection"], selected, relationships, identities),
        }
    try:
        _bounded_json(document)
        document["digest"] = export_digest(document)
    except (ValueError, RecursionError) as exc:
        from scl.contracts import ServiceError

        raise ServiceError("export.size", str(exc)) from exc
    return document


def _bounded_json(document):
    remaining = MAX_DOCUMENT_BYTES
    count = 0
    pending = [(document, 0)]
    while pending:
        value, depth = pending.pop()
        count += 1
        if count > MAX_ITEMS or depth > 40:
            raise ValueError("export exceeds JSON structure limits")
        if isinstance(value, str):
            remaining -= len(value.encode("utf-8")) + 2
        elif isinstance(value, list):
            if len(value) > MAX_ITEMS:
                raise ValueError("export exceeds JSON structure limits")
            pending.extend((item, depth + 1) for item in value)
        elif isinstance(value, dict):
            if len(value) > MAX_ITEMS or any(not isinstance(key, str) for key in value):
                raise ValueError("export has an invalid object")
            pending.extend((item, depth + 1) for pair in value.items() for item in pair)
        elif value is None or type(value) in (int, float, bool):
            remaining -= len(json.dumps(value, allow_nan=False))
        else:
            raise ValueError("export must consist of JSON data")
        if remaining < 0:
            raise ValueError("export exceeds the JSON size limit")


def _path_ok(path):
    # Portable POSIX spelling. Reject Windows drive syntax, separators and
    # controls too, even though verification never writes embedded paths.
    return (isinstance(path, str) and 0 < len(path) <= 4096 and not any(ord(char) < 32 for char in path)
            and not any(char in path for char in "\\:#")
            and all(part not in {"", ".", ".."} for part in path.split("/")))


def _matches(pattern, value):
    return isinstance(value, str) and pattern.fullmatch(value) is not None


def _source_data(sources, problems, not_checked):
    aliases, captures, missing = {}, {}, set()
    for source in sources:
        if (not isinstance(source, dict)
                or set(source) - {"alias", "path", "ref", "status", "sha256", "content_base64"}
                or not _matches(TOKEN, source.get("alias")) or ":" in source["alias"]
                or not _path_ok(source.get("path")) or not isinstance(source.get("ref"), str)
                or not _matches(SHA256, source.get("sha256"))
                or source.get("status") not in ("current", "verified", "verified-git")):
            problems.append("invalid source declaration or unsafe source path")
            continue
        alias, path = source["alias"], source["path"]
        if alias in aliases:
            problems.append(f"source alias repeats: {alias}")
            continue
        aliases[alias] = source
        if "content_base64" not in source:
            missing.add(alias)
            continue
        content = source["content_base64"]
        try:
            if not isinstance(content, str) or len(content) > 4 * ((MAX_SOURCE_BYTES + 2) // 3):
                raise ValueError("invalid or oversized base64")
            payload = base64.b64decode(content, validate=True)
            if len(payload) > MAX_SOURCE_BYTES or hashlib.sha256(payload).hexdigest() != source["sha256"]:
                raise ValueError("content does not match the declared source digest")
            text = payload.decode("utf-8")
            if path in captures and captures[path] != text:
                raise ValueError("source path has conflicting content")
            captures[path] = text
        except (ValueError, binascii.Error) as exc:
            problems.append(f"source {alias}: {exc}")
    if missing:
        not_checked.append("source bytes omitted: " + ", ".join(sorted(missing)))
    return aliases, captures


def verify_export(document) -> dict:
    """Verify a bounded, inert JSON payload, including the edges in a partial graph."""
    from scl.foundations import _cited_aliases, _linkage_endpoints, _warrant_references, context_identity
    from scl.model import (CONTRIBUTES, MODEL_ID, SUPPORTED_METAMODELS, TYPE_PREFIX, Loaded, _pairs,
                           legal_for, qualified, structural_findings)

    problems: list[str] = []
    not_checked: list[str] = []
    try:
        if not isinstance(document, dict) or document.get("format") != FORMAT:
            raise ValueError("not an SCL model export")
        _bounded_json(document)
        if set(document) - {"format", "scope", "time", "interpretation", "records", "relationships", "sources",
                            "validation", "context", "digest"}:
            raise ValueError("unknown export fields")
        if not _matches(SHA256, document.get("digest")) or document["digest"] != export_digest(document):
            raise ValueError("digest does not match the content")
        validation = document.get("validation")
        if not isinstance(validation, dict) or validation != {"status": "valid", "complete": True, "findings": []}:
            raise ValueError("the export does not record a complete, valid model")
        scope, time, info = (document.get(key) for key in ("scope", "time", "interpretation"))
        if not isinstance(scope, dict) or scope.get("kind") not in ("model", "realisation"):
            raise ValueError("invalid export scope")
        if scope.get("coverage", "local") != "local" or set(scope) - {
                "kind", "realisation", "selection", "coverage", "model_id", "external_references"}:
            raise ValueError("unsupported export scope")
        if not isinstance(time, dict) or time.get("mode") not in ("current", "as_of"):
            raise ValueError("invalid export time")
        if not isinstance(info, dict) or set(info) != {"name", "version", "digest", "metamodel"}:
            raise ValueError("invalid interpretation")
        metamodel = info["metamodel"]
        if not isinstance(metamodel, dict) or not all(isinstance(info[key], str) for key in ("name", "version")):
            raise ValueError("invalid interpretation")
        name, version = info["name"], info["version"]
        if ((name, version) not in SUPPORTED_METAMODELS or (name, version) != (metamodel.get("name"), metamodel.get("version"))
                or info["digest"] != hashlib.sha256(_canonical(metamodel)).hexdigest()):
            raise ValueError("interpretation identity or digest does not match")
        if time.get("mode") == "as_of" and time.get("interpretation") != {
                "name": name, "version": version, "digest": info["digest"]}:
            raise ValueError("recorded interpretation does not match the export")
        records, relationships, sources = (document.get(key) for key in ("records", "relationships", "sources"))
        if not all(isinstance(items, list) for items in (records, relationships, sources)):
            raise ValueError("records, relationships and sources must be arrays")
        by_id = {}
        for item in records:
            if (not isinstance(item, dict) or not _matches(TOKEN, item.get("id"))
                    or not isinstance(item.get("type"), str) or item["type"] not in TYPE_PREFIX
                    or ":" in item["id"] or not item["id"].startswith(TYPE_PREFIX[item["type"]])
                    or not isinstance(item.get("metadata", {}), dict)):
                raise ValueError("records are not identified model objects")
            by_id[item["id"]] = item
        if len(by_id) != len(records):
            raise ValueError("record ids repeat")
        scoped = scope["kind"] == "realisation"
        if scoped:
            context = document.get("context")
            realisation = scope.get("realisation")
            if (not _matches(TOKEN, realisation) or by_id.get(realisation, {}).get("type") != "Realisation"
                    or not isinstance(context, dict) or context.get("realisation") != realisation
                    or context.get("complete") is not True or context.get("status") != "resolved"
                    or context.get("unavailable") != [] or context.get("time") != time
                    or context.get("selection") != scope.get("selection") or scope.get("selection") not in ("closure", "foundation")
                    or not _matches(SHA256, context.get("identity"))):
                raise ValueError("inconsistent realisation context")
        elif "context" in document or "realisation" in scope or "selection" in scope:
            raise ValueError("model scope cannot carry a realisation context")
        model_identity = scope.get("model_id")
        if model_identity is not None and not _matches(MODEL_ID, model_identity):
            raise ValueError("invalid local model identity")
        rel_ids, external = set(), set()
        legal = legal_for(version)
        for rel in relationships:
            if (not isinstance(rel, dict) or not all(_matches(TOKEN, rel.get(key)) for key in ("id", "type", "from", "to"))
                    or rel["id"] in rel_ids or rel["type"] not in legal):
                raise ValueError("invalid or repeated relationship")
            rel_ids.add(rel["id"])
            start, end = by_id.get(rel["from"]), by_id.get(rel["to"])
            if rel["type"] == CONTRIBUTES:
                endpoint = qualified(rel["from"])
                if not model_identity or not endpoint or endpoint[0] == model_identity or not end or end["type"] != "Intent":
                    raise ValueError("invalid external contribution endpoint")
                external.add(rel["from"])
            elif not start or not end or not _pairs(legal[rel["type"]], start["type"], end["type"]):
                raise ValueError(f"missing or invalid relationship endpoint: {rel['id']}")
        if scope.get("external_references", []) != sorted(external):
            raise ValueError("external references do not match the local relationship graph")
        if external:
            not_checked.append("external references (local export)")
        aliases, captures = _source_data(sources, problems, not_checked)
        if not _cited_aliases(by_id) <= aliases.keys():
            problems.append("a cited source is omitted")
        if scoped:
            for record in records:
                metadata = record.get("metadata", {})
                needs = _warrant_references(metadata.get("epistemic"))
                if record["type"] == "Linkage":
                    needs.extend(_linkage_endpoints(record) or [])
                if any(key not in by_id for key in needs):
                    problems.append(f"missing context dependency for {record['id']}")
        if not problems:
            with tempfile.TemporaryDirectory() as scratch:
                # The empty directory is a containment root for the existing
                # structural checker. Embedded content is supplied in memory.
                loaded = Loaded(root=Path(scratch), nodes=records, relationships=relationships,
                                sources=list(aliases.values()), metamodel=metamodel, captures=captures,
                                model_identity=model_identity,
                                unchecked_sources={alias for alias, source in aliases.items() if "content_base64" not in source})
                findings = structural_findings(loaded, check_archives=False)
                if any("pin" in rel for rel in relationships):
                    not_checked.append("legacy pin archive content")
                if scoped:
                    identities = {alias: {k: source[k] for k in ("path", "sha256")} for alias, source in aliases.items()}
                    actual = context_identity(loaded, realisation, scope["selection"], by_id, relationships, identities)
                    if context["identity"] != actual:
                        problems.append("context identity does not match the selected graph and sources")
                    findings = [f for f in findings if f.rule not in {
                        "trace.reach-intent", "trace.coverage", "model.participants", "model.steps", "cairn.bind",
                    }]
                    not_checked.append("whole-model structure (partial local graph)")
                problems += [f"{finding.rule}: {finding.message} ({finding.record_id})" for finding in findings]
    except (ValueError, TypeError, KeyError, AttributeError, OSError, RecursionError) as exc:
        problems.append(str(exc))
    return {"verified": not problems, "problems": problems, "not_checked": not_checked, "meaning": INTEGRITY}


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
        try:
            with Path(path).open("rb") as handle:
                payload = handle.read(MAX_DOCUMENT_BYTES + 1)
            if len(payload) > MAX_DOCUMENT_BYTES:
                raise ValueError("Export exceeds the file size limit.")
            return cls(json.loads(payload.decode("utf-8")))
        except (UnicodeError, RecursionError) as exc:
            raise ValueError("Export is not bounded UTF-8 JSON.") from exc

    def get_record(self, record_id: str) -> dict | None:
        return self.records.get(record_id)

    def identity(self) -> dict:
        document = self.document
        return {"digest": document["digest"], "scope": document["scope"], "time": document["time"],
                "interpretation": {k: v for k, v in document["interpretation"].items() if k != "metamodel"}}
