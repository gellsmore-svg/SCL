"""Isolated graph changes. Canonical files are never written by domain operations."""
from __future__ import annotations

from copy import deepcopy
import hashlib
import json
from pathlib import Path
import re

from scl.contracts import MAX_PROPOSAL_CHANGES, ServiceError
from scl.findings import Finding
from scl.model import BASIS, STATUS, TYPE_PREFIX, Loaded, structural_findings


def canonical(value) -> bytes:
    return (json.dumps(value, sort_keys=True, separators=(",", ":"), ensure_ascii=False) + "\n").encode()


def digest(value) -> str:
    return hashlib.sha256(canonical(value)).hexdigest()


def identifier(kind: str, name: str) -> str:
    if kind not in TYPE_PREFIX:
        raise ServiceError("record.id-prefix", f"Unknown record type {kind}; query get_metamodel.")
    slug = re.sub(r"[^a-z0-9]+", "-", name.lower()).strip("-")
    if not slug:
        raise ServiceError("record.shape", "Supply a meaningful name or explicit id.")
    return TYPE_PREFIX[kind] + slug


def relationship(kind: str, source: str, target: str, rationale: str | None = None) -> dict:
    return {"id": f"{source}-{kind}-{target}", "type": kind, "from": source, "to": target,
            "rationale": rationale or f"{source} {kind} {target} in the proposed IOMR interaction."}


def normalize(changes: list[dict], origin: str) -> list[dict]:
    if origin not in {"human-authored", "ai-inferred"}:
        raise ServiceError("proposal.origin", "Origin must be human-authored or ai-inferred; neither grants approval.")
    if not isinstance(changes, list) or not changes or len(changes) > MAX_PROPOSAL_CHANGES:
        raise ServiceError("request.shape", f"Supply between 1 and {MAX_PROPOSAL_CHANGES} changes.")
    output = deepcopy(changes)
    for change in output:
        op = change.get("op")
        if op == "add_record":
            record = change["record"]
            if "id" not in record:
                record["id"] = identifier(record["type"], record["name"])
            metadata = record.setdefault("metadata", {})
            metadata.setdefault("basis", "inferred" if origin == "ai-inferred" else "stated")
        elif op == "add_relationship":
            rel = change["relationship"]
            rel.setdefault("id", f"{rel['from']}-{rel['type']}-{rel['to']}")
        elif op not in {
            "update_record",
            "remove_relationship",
            "retire_record",
            "declare_source",
            "capture_source",
            "add_question",
            "update_question",
            "migrate_metamodel", "amend_metamodel",
        }:
            raise ServiceError(
                "change.operation",
                "Use add_record, update_record, add_relationship, remove_relationship, retire_record, declare_source, capture_source, add_question, update_question, migrate_metamodel or amend_metamodel.",
            )
    return output


# Change-list digests of proposals currently being applied, keyed by object
# identity. apply_changes hashes the whole change list once instead of once
# per record (which made large proposals quadratic). Entries exist only for
# the duration of one apply_changes call.
_APPLYING_DIGESTS: dict[int, str] = {}


def _change_digest(proposal: dict) -> str:
    cached = _APPLYING_DIGESTS.get(id(proposal["changes"]))
    return cached if cached is not None else digest(proposal["changes"])


def _provenance(record: dict, proposal: dict, reviewer: str, original: dict | None,
                authoring: dict[str, list[dict]] | None) -> None:
    metadata = record.setdefault("metadata", {})
    # The basis this record carried as submitted, kept verbatim as a claim
    # (#90). It never grants authority: committed basis and original_basis
    # below are still normalised, so an agent-carried "stated" stays
    # distinguishable from an agent inference without reading proposals.
    claimed_basis = metadata.get("basis")
    # Record the basis and status from before this patch. A caller cannot
    # label a new inferred record as stated, and an update must not rewrite
    # the history of the record it replaced.
    if original is None:
        prior_status = record.get("status")
        if proposal.get("origin") == "ai-inferred":
            prior_basis = "inferred"
        else:
            prior_basis = metadata.get("basis")
    else:
        prior_metadata = original.get("metadata") or {}
        prior_basis = prior_metadata.get("basis")
        prior_status = original.get("status")
    entry = {"proposal_id": proposal["id"], "change_digest": _change_digest(proposal),
             "origin": proposal["origin"], "author_claim": proposal["author"],
             "original_basis": prior_basis, "claimed_basis": claimed_basis, "original_status": prior_status,
             "inference": metadata.get("inference"), "evidence": deepcopy(metadata.get("evidence", [])),
             "reviewer": reviewer, "previous_record_digest": digest(original) if original else None}
    # Never trust caller-supplied provenance, or erase historical changes on update.
    if authoring is None:
        history = deepcopy((original or {}).get("metadata", {}).get("provenance", []))
        metadata["provenance"] = history + [entry]
    else:
        authoring.setdefault(record["id"], []).append(entry)
        metadata["provenance"] = [entry]
    if proposal.get("origin") == "ai-inferred" or prior_basis == "inferred":
        metadata["basis"] = "derived"
    if metadata.get("slice"):
        entry["slice"] = metadata.pop("slice")


def apply_changes(loaded: Loaded, proposal: dict, reviewer: str = "pending-review") -> tuple[Loaded, dict]:
    key = id(proposal["changes"])
    _APPLYING_DIGESTS[key] = digest(proposal["changes"])
    try:
        return _apply_changes(loaded, proposal, reviewer)
    finally:
        _APPLYING_DIGESTS.pop(key, None)


def _apply_changes(loaded: Loaded, proposal: dict, reviewer: str) -> tuple[Loaded, dict]:
    candidate = deepcopy(loaded)
    from scl.model import active_version

    authoring = candidate.authoring if active_version(candidate) == "2.1.0" else None
    nodes = candidate.by_id
    links = {r["id"]: r for r in candidate.relationships}
    affected, removed, destructive = set(), [], []
    metamodel_ops = {"migrate_metamodel", "amend_metamodel"}
    if any(change.get("op") in metamodel_ops for change in proposal["changes"]):
        if len(proposal["changes"]) != 1:
            raise ServiceError("metamodel.migration", "Propose a metamodel change on its own; review record changes separately.")
        if proposal["changes"][0]["op"] == "migrate_metamodel":
            _migrate_metamodel(candidate, proposal["changes"][0])
        else:
            from scl.metamodel_patch import amend_metamodel

            amend_metamodel(candidate, proposal["changes"][0])
        return candidate, {"affected_records": [], "removed_relationships": [], "destructive_changes": [],
                           "dependants": []}
    for change in proposal["changes"]:
        from scl.foundations import foundation_violation

        violation = foundation_violation(candidate, change, nodes, links)
        if violation:
            raise ServiceError("foundation.implicit", violation[1], violation[0])
        op = change["op"]
        if op == "declare_source":
            from scl.model import contained_path
            source = deepcopy(change["source"])
            if not all(isinstance(source.get(k), str) and source[k].strip() for k in ("alias", "path", "ref")):
                raise ServiceError("ref.evidence", "Source needs alias, repository-relative path and immutable reference.")
            if any(s["alias"] == source["alias"] for s in candidate.sources):
                raise ServiceError("ref.evidence", "Source alias already exists; reuse it.")
            path = contained_path(loaded.root, source["path"])
            if path is None or not path.is_file():
                raise ServiceError("ref.evidence", "Source must be an existing file inside the project.")
            candidate.sources.append(source)
        elif op == "capture_source":
            _capture_source(candidate, change)
        elif op == "add_question":
            from scl.questions import normalize_question

            candidate.questions.append(normalize_question(change.get("question"), candidate.questions))
            candidate.questions_changed = True
        elif op == "update_question":
            _update_question(candidate, change)
        elif op == "add_record":
            node = deepcopy(change["record"])
            rid = node["id"]
            if rid in nodes:
                raise ServiceError("record.id-prefix", "Record already exists; reuse its id or update it.", rid)
            from scl.foundations import names_conflict
            from scl.model import active_version

            if names_conflict(nodes, node, active_version(candidate)):
                raise ServiceError("record.duplicate", "Same-type record with this name exists; find and reuse it.", rid)
            _check_record(node)
            if node.get("status") == "retired":
                raise ServiceError("status.transition", "New records cannot start retired; use retire_record with a successor.", rid)
            _provenance(node, proposal, reviewer, None, authoring)
            nodes[rid] = node
            candidate.nodes.append(node)
            affected.add(rid)
        elif op in {"update_record", "retire_record"}:
            rid = change["id"]
            if rid not in nodes:
                raise ServiceError("record.missing", "Find an existing record before updating it.", rid)
            old = deepcopy(nodes[rid])
            if old.get("status") == "retired":
                raise ServiceError("status.transition", "Retired records are immutable; add a replacement.", rid)
            patch = deepcopy(change.get("patch", {}))
            if any(key in patch for key in ("id", "type")):
                raise ServiceError("record.identity", "Record id and type are immutable; retire/supersede instead.", rid)
            if op == "retire_record":
                if not isinstance(change.get("reason"), str) or len(change["reason"].strip()) < 20:
                    raise ServiceError("change.destructive", "Retirement requires a reason of at least 20 characters.", rid)
                patch["status"] = "retired"
                replacement = change.get("superseded_by")
                if not replacement:
                    raise ServiceError("status.discipline", "Retirement requires superseded_by and a same-type replacement.", rid)
                rel = relationship("supersedes", replacement, rid, change.get("reason"))
                if rel["id"] in links or any(
                    (item["from"], item["type"], item["to"]) == (rel["from"], rel["type"], rel["to"])
                    for item in links.values()
                ):
                    raise ServiceError("rel.identity", "Relationship already exists; reuse it.", rel["id"])
                links[rel["id"]] = rel
                destructive.append(rid)
            if patch.get("status") == "retired" and op != "retire_record":
                raise ServiceError("status.transition", "Use retire_record to preserve supersession history.", rid)
            if "metadata" in patch:
                # JSON merge patch: a null value removes that metadata key.
                merged = {**old.get("metadata", {}), **patch["metadata"]}
                patch["metadata"] = {key: value for key, value in merged.items() if value is not None}
            # A null status patch removes the optional label.
            if "status" in patch and patch["status"] is None:
                nodes[rid].pop("status", None)
                patch.pop("status")
            nodes[rid].update(patch)
            _check_record(nodes[rid])
            _provenance(nodes[rid], proposal, reviewer, old, authoring)
            affected.add(rid)
        elif op == "add_relationship":
            rel = deepcopy(change["relationship"])
            if "pin" in rel:
                # Pins are legacy data. Existing ones stay readable and migrate
                # explicitly; new ones are not authored (#69).
                raise ServiceError("realisation.pin", "Pins are no longer authored. Reference the foundation without a pin and read by date with as_of.", rel.get("id", ""))
            if rel["id"] in links or any((r["from"], r["type"], r["to"]) == (rel["from"], rel["type"], rel["to"]) for r in links.values()):
                raise ServiceError("rel.identity", "Relationship already exists; reuse it.", rel["id"])
            links[rel["id"]] = rel
            affected.update((rel["from"], rel["to"]))
        elif op == "remove_relationship":
            rid = change["id"]
            if not isinstance(change.get("reason"), str) or len(change["reason"].strip()) < 20:
                raise ServiceError("change.destructive", "Removing a link requires a reason of at least 20 characters.", rid)
            if rid not in links:
                raise ServiceError("rel.missing", "Relationship is absent; refresh the model.", rid)
            rel = links.pop(rid)
            removed.append(rid)
            destructive.append(rid)
            affected.update((rel["from"], rel["to"]))
    candidate.relationships = list(links.values())
    return candidate, {"affected_records": sorted(affected), "removed_relationships": removed,
                       "destructive_changes": destructive,
                       "dependants": dependants(candidate, affected)}


def _migrate_metamodel(candidate: Loaded, change: dict) -> None:
    """Change the project's metamodel version as one reviewed transition (#89 B).

    Records are not rewritten. The shipped metamodel for the target replaces
    metamodel.json byte for byte, and imk.json gains the version and a stable
    model_id. Trusted replay reproduces it with trusted code, so a proposal
    cannot supply metamodel content of its own.
    """
    from scl.bootstrap import METAMODELS, shipped_metamodel
    from scl.foundations import migration_plan
    from scl.model import MODEL_ID, active_version

    unknown = set(change) - {"op", "target", "model_id"}
    if unknown:
        raise ServiceError("metamodel.migration", "migrate_metamodel accepts only target and model_id: " + ", ".join(sorted(unknown)))
    target = change.get("target")
    if target not in METAMODELS:
        raise ServiceError("metamodel.identity", f"Migration target must be one of {', '.join(sorted(METAMODELS))}.")
    current = active_version(candidate)
    if candidate.metamodel != json.loads(shipped_metamodel(current)):
        raise ServiceError("metamodel.customised",
                           f"metamodel.json differs from the shipped iomr-evolved {current} metamodel. "
                           "A customised metamodel needs a designed migration, not a replacement.")
    if target == current:
        raise ServiceError("metamodel.migration", f"The project already uses {target}; nothing to migrate.")
    blocking = migration_plan(candidate, target)["blocking_records"]
    if blocking:
        raise ServiceError("metamodel.rollback", f"Records need {current}: retire or remove them before migrating to {target}: "
                           + ", ".join(blocking))
    model_id = change.get("model_id")
    if model_id is not None and (not isinstance(model_id, str) or not MODEL_ID.fullmatch(model_id)):
        raise ServiceError("metamodel.model_id", "model_id must be lowercase letters, digits, dots and hyphens.")
    if candidate.model_identity is not None and model_id not in (None, candidate.model_identity):
        raise ServiceError("metamodel.model_id",
                           f"model_id is a stable identity; this project is already {candidate.model_identity!r}.")
    if target == "2.1.0" and candidate.model_identity is None and model_id is None:
        raise ServiceError("metamodel.model_id", "Name the project's stable model_id when migrating to 2.1.0.")
    candidate.metamodel_write = shipped_metamodel(target)
    candidate.metamodel = json.loads(candidate.metamodel_write)
    if model_id is not None:
        candidate.model_identity = model_id
    candidate.config_changed = True


def _check_record(node):
    metadata = node.get("metadata", {})
    if not isinstance(metadata, dict):
        raise ServiceError("record.shape", "metadata must be an object.")
    for key in ("name", "description"):
        if not isinstance(node.get(key), str) or not node[key].strip():
            raise ServiceError("record.shape", f"Record needs a non-empty {key}.", node.get("id", ""))
    if (node.get("status") is not None and node.get("status") not in STATUS) or metadata.get("basis") not in BASIS:
        raise ServiceError("status.discipline", "Supply a supported basis and, if present, a supported status label.", node["id"])
    if metadata.get("basis") == "inferred" and not str(metadata.get("inference", "")).strip():
        raise ServiceError("slice.inference", "Explain the original inference in metadata.inference.", node["id"])


def candidate_findings(candidate: Loaded) -> list[Finding]:
    findings = structural_findings(candidate)
    findings.extend(Finding("author.invented", "Integrated records cannot retain inferred basis.", n["id"])
                    for n in candidate.nodes if n.get("metadata", {}).get("basis") == "inferred")
    if candidate.questions_changed:
        from scl.questions import RISK_LEVELS, FIELDS

        seen = set()
        for question in candidate.questions:
            record_id = str(question.get("ID", ""))
            if record_id in seen:
                findings.append(Finding("questions.fields", "duplicate question id", record_id))
            seen.add(record_id)
            missing = [field for field in FIELDS if not question.get(field)]
            if missing:
                findings.append(Finding("questions.fields", f"missing {', '.join(missing)}", record_id))
            if question.get("Risk Level") not in RISK_LEVELS:
                findings.append(Finding("questions.fields", "Risk Level is not in the allowed set", record_id))
    return findings


# A product file is copied whole. 32 MB covers the largest tracked research
# table in the consumer repositories without splitting bytes across proposals.
MAX_CAPTURE_BYTES = 32_000_000

_CAPTURE_SUFFIXES = {".md", ".txt", ".json", ".yml", ".yaml", ".rst", ".toml"}


def captured_source_path(model_location: str, alias: str, original: str) -> str:
    if not isinstance(alias, str) or re.fullmatch(r"[a-z][a-z0-9-]*", alias) is None:
        raise ServiceError("ref.evidence", "Source alias must be a lowercase identifier.", str(alias))
    if not isinstance(model_location, str) or not model_location.strip() or ".." in model_location.split("/"):
        raise ServiceError("storage.path", "Model location is not usable for a captured source.")
    if not isinstance(original, str) or not original.strip():
        raise ServiceError("ref.evidence", "Captured source needs its original repository path.", alias)
    lower = original.lower()
    if lower.endswith(".cairn.md"):
        suffix = ".cairn.md"
    else:
        suffix = Path(original).suffix.lower()
        if suffix not in _CAPTURE_SUFFIXES:
            suffix = ".txt"
    return f"{model_location.strip('/')}/sources/{alias}{suffix}"


def _capture_source(candidate: Loaded, change: dict) -> None:
    from scl.model import contained_path

    source = change.get("source")
    content = change.get("content")
    if not isinstance(source, dict) or not isinstance(content, str):
        raise ServiceError("ref.evidence", "Captured source needs source metadata and UTF-8 content.")
    if not all(isinstance(source.get(key), str) and source[key].strip() for key in ("alias", "path", "ref")):
        raise ServiceError("ref.evidence", "Source needs alias, repository-relative path and immutable reference.")
    if len(content.encode()) > MAX_CAPTURE_BYTES:
        raise ServiceError("request.size", "Captured file exceeds 32000000 bytes, so it cannot be copied whole.", source["alias"])
    if any(item.get("alias") == source["alias"] for item in candidate.sources):
        raise ServiceError("ref.evidence", "Source alias already exists; reuse it.", source["alias"])
    original = contained_path(candidate.root, source["path"])
    if original is not None and original.is_file():
        try:
            # Decode the raw bytes. Path.read_text translates newlines and would drop CR.
            disk = original.read_bytes().decode("utf-8")
        except UnicodeError as exc:
            raise ServiceError("ref.evidence", "Only UTF-8 text can be captured into the model.", source["alias"]) from exc
        if disk != content:
            raise ServiceError("ref.evidence", "Captured content does not match the file.", source["alias"])
    destination = captured_source_path(candidate.model_location, source["alias"], source["path"])
    if contained_path(candidate.root, destination) is None:
        raise ServiceError("storage.path", "Captured source must stay inside the project.", destination)
    if any(item.get("path") == destination for item in candidate.sources):
        raise ServiceError("ref.evidence", "Captured path is already a source.", destination)
    candidate.sources.append({
        "alias": source["alias"],
        "path": destination,
        "ref": source["ref"],
        "captured_from": source["path"],
    })
    candidate.captures[destination] = content


def _update_question(candidate: Loaded, change: dict) -> None:
    from scl.questions import FIELDS, normalize_question

    question_id = change.get("id")
    patch = change.get("patch")
    if not isinstance(question_id, str) or not question_id.strip() or not isinstance(patch, dict):
        raise ServiceError("questions.fields", "Update a question by id with a patch object.")
    if "ID" in patch and patch["ID"] != question_id:
        raise ServiceError("questions.fields", "Question ID is immutable.", question_id)
    current = next((item for item in candidate.questions if item.get("ID") == question_id), None)
    if current is None:
        raise ServiceError("questions.fields", "Question is not in the register.", question_id)
    merged = dict(current)
    for key, value in patch.items():
        if key not in FIELDS:
            raise ServiceError("questions.fields", f"Unknown question field {key}.", question_id)
        merged[key] = value
    merged["ID"] = question_id
    others = [item for item in candidate.questions if item.get("ID") != question_id]
    checked = normalize_question(merged, others)
    candidate.questions = [checked if item.get("ID") == question_id else item for item in candidate.questions]
    candidate.questions_changed = True


def dependants(loaded: Loaded, ids) -> list[str]:
    # Build the reverse adjacency once; rescanning every relationship and node
    # for each visited record made this quadratic on large proposals.
    incoming: dict[str, list[str]] = {}
    for r in loaded.relationships:
        incoming.setdefault(r["to"], []).append(r["from"])
    for n in loaded.nodes:
        for step in n.get("steps", []):
            for target in {*step.get("binds", []), step.get("from"), step.get("to")}:
                if target is not None:
                    incoming.setdefault(target, []).append(n["id"])
    seen, pending = set(ids), list(ids)
    while pending:
        current = pending.pop()
        neighbours = incoming.get(current, ())
        for rid in neighbours:
            if rid not in seen:
                seen.add(rid)
                pending.append(rid)
    return sorted(seen - set(ids))
