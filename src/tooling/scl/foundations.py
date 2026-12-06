"""Additive iomr-evolved 2.1.0 rules.

2.0.0 projects never reach this module from structural validation. These checks
do not grant approval, and a label is never an authorisation decision.
"""

from __future__ import annotations

import hashlib
import json
from pathlib import Path

from scl.contracts import ServiceError
from scl.findings import Finding
from scl.model import Loaded, active_version, contained_path

STATEMENT_TYPES = {"premise", "observation", "definition", "inference", "hypothesis"}
WARRANT_KINDS = {"empirical", "deduction", "revelation", "demonstration", "coherence", "compatibility", "unresolved"}
ADOPTION = {"adopted", "provisional", "undetermined", "rejected"}
POSITIVE_WARRANTS = {"empirical", "deduction", "revelation", "demonstration", "coherence"}
PIN_COMPATIBILITY = {"exact", "compatible"}
ORGANISATIONAL = {"Foundation", "Realisation", "Domain", "Linkage"}

GROUP_KEYS = {"id", "namespace", "name", "entity_types", "domains", "realisations", "labels", "min", "max"}
ASSIGNMENT_KEYS = {"group", "record", "labels"}
DOCUMENT_KEYS = {"groups", "assignments"}
SCOPE_KEYS = ("entity_types", "domains", "realisations")


def authority_block(node: dict) -> dict | None:
    metadata = node.get("metadata")
    if not isinstance(metadata, dict):
        return None
    authority = metadata.get("authority")
    return authority if isinstance(authority, dict) else None


def authority_context_id(node: dict) -> str:
    authority = authority_block(node)
    if authority is None:
        return ""
    context = authority.get("context")
    return context if isinstance(context, str) else ""


def foundation_governed(node: dict, by_id: dict) -> bool:
    if node.get("type") == "Foundation":
        return True
    authority = authority_block(node)
    if authority is None:
        return False
    if authority.get("kind") == "foundation":
        return True
    context = authority.get("context")
    return isinstance(context, str) and by_id.get(context, {}).get("type") == "Foundation"


def names_conflict(nodes: dict, node: dict, version: str) -> bool:
    """Same-context names collide. Cross-context names are left for review."""
    name = str(node.get("name", "")).casefold()
    same = [
        other
        for other in nodes.values()
        if other.get("type") == node.get("type") and str(other.get("name", "")).casefold() == name
    ]
    if not same:
        return False
    if version != "2.1.0":
        return True
    context = authority_context_id(node)
    return any(authority_context_id(other) == context for other in same)


def foundation_violation(candidate: Loaded, change: dict, nodes: dict, links: dict) -> tuple[str, str] | None:
    """Return (record id, message) when a change rewrites foundation meaning without the flag."""
    if active_version(candidate) != "2.1.0":
        return None
    if change.get("foundation_change") is True:
        return None
    if "foundation_change" in change and change.get("foundation_change") is not False:
        return ("", "foundation_change must be true or omitted. It does not approve the proposal.")
    op = change.get("op")
    if op == "add_record":
        node = change.get("record") if isinstance(change.get("record"), dict) else {}
        record_id = node.get("id")
        if isinstance(record_id, str) and record_id in nodes:
            return None
        if foundation_governed(node, nodes):
            return (str(node.get("id", "")), "Adding a foundation record requires foundation_change. The flag does not approve the proposal.")
        return None
    if op in {"update_record", "retire_record"}:
        node = nodes.get(change.get("id"))
        if node and foundation_governed(node, nodes):
            return (str(change.get("id")), "Changing a foundation record requires foundation_change. The flag does not approve the proposal.")
        return None
    if op == "add_relationship":
        relationship = change.get("relationship") if isinstance(change.get("relationship"), dict) else {}
        source = nodes.get(relationship.get("from"))
        if source and foundation_governed(source, nodes):
            return (str(relationship.get("from")), "A relationship from a foundation record requires foundation_change. The flag does not approve the proposal.")
        return None
    if op == "remove_relationship":
        relationship = links.get(change.get("id"))
        source = nodes.get(relationship.get("from")) if isinstance(relationship, dict) else None
        if source and foundation_governed(source, nodes):
            return (str(relationship.get("from")), "Removing a foundation relationship requires foundation_change. The flag does not approve the proposal.")
    return None


def _owners(loaded: Loaded) -> dict[str, list[str]]:
    owners: dict[str, list[str]] = {}
    for relationship in loaded.relationships:
        if isinstance(relationship, dict) and relationship.get("type") == "owned_by":
            owners.setdefault(str(relationship.get("from")), []).append(str(relationship.get("to")))
    return owners


def _acknowledged(node: dict) -> bool:
    metadata = node.get("metadata") if isinstance(node.get("metadata"), dict) else {}
    reason = metadata.get("distinct_reason")
    return metadata.get("distinct_meaning") is True and isinstance(reason, str) and len(reason.strip()) >= 20


def extension_findings(loaded: Loaded) -> list[Finding]:
    findings: list[Finding] = []
    by_id = loaded.by_id
    findings.extend(_authority_findings(loaded, by_id))
    findings.extend(_duplicate_findings(loaded, by_id))
    findings.extend(_reference_findings(loaded, by_id))
    findings.extend(_domain_findings(loaded))
    findings.extend(_linkage_findings(loaded, by_id))
    findings.extend(_epistemic_findings(loaded, by_id))
    return findings


def _authority_findings(loaded: Loaded, by_id: dict) -> list[Finding]:
    findings = []
    for node in loaded.nodes:
        if not isinstance(node, dict):
            continue
        metadata = node.get("metadata")
        if not isinstance(metadata, dict) or "authority" not in metadata:
            continue
        authority = metadata.get("authority")
        record_id = str(node.get("id", ""))
        if not isinstance(authority, dict) or set(authority) != {"context", "kind"}:
            findings.append(Finding("authority.shape", "authority needs context and kind, and no other keys.", record_id))
            continue
        kind = authority.get("kind")
        context = authority.get("context")
        expected = {"foundation": "Foundation", "realisation": "Realisation"}.get(kind)
        target = by_id.get(context) if isinstance(context, str) else None
        if expected is None or target is None or target.get("type") != expected:
            findings.append(Finding("authority.context", "authority context does not match its kind.", record_id))
    return findings


def _duplicate_findings(loaded: Loaded, by_id: dict) -> list[Finding]:
    grouped: dict[tuple, list[dict]] = {}
    for node in loaded.nodes:
        if isinstance(node, dict):
            grouped.setdefault((node.get("type"), str(node.get("name", "")).casefold()), []).append(node)
    findings = []
    for items in grouped.values():
        if len(items) < 2:
            continue
        contexts = {authority_context_id(node) for node in items}
        for node in items:
            record_id = str(node.get("id", ""))
            if len(contexts) == 1:
                findings.append(Finding("identity.duplicate", "Same-type name is duplicated in one context.", record_id))
                continue
            if foundation_governed(node, by_id) or _acknowledged(node):
                continue
            findings.append(Finding(
                "identity.duplicate",
                "Same-type name exists in another context. Reuse the canonical id, or set distinct_meaning with a distinct_reason of at least 20 characters.",
                record_id,
            ))
    return findings


def _reference_findings(loaded: Loaded, by_id: dict) -> list[Finding]:
    findings = []
    for relationship in loaded.relationships:
        if not isinstance(relationship, dict) or relationship.get("type") != "references":
            continue
        record_id = str(relationship.get("id", ""))
        pin = relationship.get("pin")
        if not isinstance(pin, dict) or set(pin) != {"revision", "compatibility"}:
            findings.append(Finding("realisation.pin", "A references link needs pin.revision and pin.compatibility only.", record_id))
            continue
        revision = pin.get("revision")
        if not isinstance(revision, str) or not revision.strip():
            findings.append(Finding("realisation.pin", "pin.revision must be a non-empty string.", record_id))
        if pin.get("compatibility") not in PIN_COMPATIBILITY:
            findings.append(Finding("realisation.pin", "pin.compatibility must be exact or compatible.", record_id))
        source = by_id.get(relationship.get("from"))
        target = by_id.get(relationship.get("to"))
        if source is None or target is None or source.get("type") != "Realisation" or target.get("type") != "Foundation":
            findings.append(Finding("realisation.pin", "references runs from a Realisation to a Foundation.", record_id))
    return findings


def _domain_findings(loaded: Loaded) -> list[Finding]:
    findings = []
    owners = _owners(loaded)
    by_id = loaded.by_id
    for record_id, domains in owners.items():
        node = by_id.get(record_id)
        if node and node.get("type") in ORGANISATIONAL:
            findings.append(Finding("domain.owner", "Organisational records are not members of a domain.", record_id))
        if len(domains) > 1:
            findings.append(Finding("domain.owner", "A record has at most one owning domain.", record_id))
    return findings


def _linkage_endpoints(node: dict) -> list[str] | None:
    metadata = node.get("metadata") if isinstance(node.get("metadata"), dict) else {}
    endpoints = metadata.get("endpoints")
    if not isinstance(endpoints, list) or not all(isinstance(item, str) for item in endpoints):
        return None
    return endpoints


def _linkage_findings(loaded: Loaded, by_id: dict) -> list[Finding]:
    findings = []
    binary: dict[frozenset[str], list[str]] = {}
    for node in loaded.nodes:
        if not isinstance(node, dict) or node.get("type") != "Linkage":
            continue
        record_id = str(node.get("id", ""))
        metadata = node.get("metadata") if isinstance(node.get("metadata"), dict) else {}
        endpoints = _linkage_endpoints(node)
        relations = metadata.get("relations")
        if endpoints is None or len(endpoints) < 2 or len(set(endpoints)) != len(endpoints):
            findings.append(Finding("linkage.shape", "A linkage needs two or more distinct domain endpoints.", record_id))
            endpoints = []
        if not isinstance(relations, list) or not relations:
            findings.append(Finding("linkage.shape", "A linkage needs at least one relation.", record_id))
            relations = []
        for endpoint in endpoints:
            target = by_id.get(endpoint)
            if target is None or target.get("type") != "Domain":
                findings.append(Finding("linkage.endpoint", f"Endpoint {endpoint} is not a domain.", record_id))
        for index, relation in enumerate(relations):
            if not isinstance(relation, dict):
                findings.append(Finding("linkage.relation", f"Relation {index} is not an object.", record_id))
                continue
            meaning = relation.get("meaning")
            rationale = relation.get("rationale")
            if not isinstance(meaning, str) or not meaning.strip() or not isinstance(rationale, str) or len(rationale.strip()) < 20:
                findings.append(Finding("linkage.relation", f"Relation {index} needs a meaning and a rationale of at least 20 characters.", record_id))
            participants = relation.get("participants")
            if participants is None:
                if relation.get("from") not in endpoints or relation.get("to") not in endpoints:
                    findings.append(Finding("linkage.relation", f"Relation {index} endpoints are outside the linkage.", record_id))
            elif (
                not isinstance(participants, list)
                or len(participants) < 2
                or not all(isinstance(item, str) and item in endpoints for item in participants)
            ):
                findings.append(Finding("linkage.relation", f"Relation {index} participants must be linkage endpoints.", record_id))
        if len(endpoints) == 2:
            binary.setdefault(frozenset(endpoints), []).append(record_id)
    if _pair_check_enabled(loaded):
        for record_ids in binary.values():
            if len(record_ids) > 1:
                for record_id in sorted(record_ids):
                    findings.append(Finding(
                        "linkage.pair",
                        "Candidate pair check: more than one binary linkage uses this domain pair. This check is opt-in and is not a settled invariant.",
                        record_id,
                    ))
    return findings


def _pair_check_enabled(loaded: Loaded) -> bool:
    path = loaded.root / "imk.json"
    if not path.is_file():
        return False
    try:
        config = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return False
    return isinstance(config, dict) and config.get("linkagePairCheck") == "candidate"


def pair_linkage_report(loaded: Loaded) -> list[dict]:
    """Candidate report. It does not decide validity."""
    grouped: dict[frozenset[str], list[str]] = {}
    for node in loaded.nodes:
        if not isinstance(node, dict) or node.get("type") != "Linkage":
            continue
        endpoints = _linkage_endpoints(node)
        if endpoints is None or len(endpoints) != 2:
            continue
        grouped.setdefault(frozenset(endpoints), []).append(str(node.get("id")))
    report = []
    for endpoints, record_ids in sorted(grouped.items(), key=lambda item: sorted(item[0])):
        if len(record_ids) > 1:
            report.append({"endpoints": sorted(endpoints), "linkages": sorted(record_ids)})
    return report


def _ground_ok(ground: str, loaded: Loaded) -> bool:
    if ground in loaded.by_id:
        return True
    if ":" not in ground:
        return False
    from scl.model import _evidence_finding

    sources = {item.get("alias"): item for item in loaded.sources if isinstance(item, dict) and isinstance(item.get("alias"), str)}
    return _evidence_finding(loaded.root, sources, ground, "") is None


def _epistemic_findings(loaded: Loaded, by_id: dict) -> list[Finding]:
    del by_id
    findings = []
    for node in loaded.nodes:
        if not isinstance(node, dict):
            continue
        metadata = node.get("metadata") if isinstance(node.get("metadata"), dict) else {}
        if "epistemic" not in metadata:
            continue
        record_id = str(node.get("id", ""))
        epistemic = metadata.get("epistemic")
        if not isinstance(epistemic, dict) or set(epistemic) != {"statement_type", "warrant", "adoption"}:
            findings.append(Finding("epistemic.shape", "epistemic needs statement_type, warrant and adoption, and no other keys.", record_id))
            continue
        if epistemic.get("statement_type") not in STATEMENT_TYPES or epistemic.get("adoption") not in ADOPTION:
            findings.append(Finding("epistemic.vocabulary", "statement_type or adoption is outside the experimental vocabulary.", record_id))
        warrant = epistemic.get("warrant")
        if not isinstance(warrant, dict) or set(warrant) != {"kind", "grounds"}:
            findings.append(Finding("epistemic.warrant", "warrant needs kind and grounds, and no other keys.", record_id))
            continue
        kind = warrant.get("kind")
        grounds = warrant.get("grounds")
        if kind not in WARRANT_KINDS:
            findings.append(Finding("epistemic.vocabulary", "warrant kind is outside the experimental vocabulary.", record_id))
        if not isinstance(grounds, list) or not all(isinstance(item, str) for item in grounds):
            findings.append(Finding("epistemic.grounds", "grounds must be a list of strings.", record_id))
            continue
        if kind in POSITIVE_WARRANTS and not grounds:
            findings.append(Finding("epistemic.grounds", "A positive warrant needs at least one ground. Compatibility and unresolved may be empty.", record_id))
        for ground in grounds:
            if not _ground_ok(ground, loaded):
                findings.append(Finding("epistemic.grounds", f"Ground {ground} is not a record or a resolvable citation.", record_id))
    return findings


def explicit_dependants(loaded: Loaded, record_id: str) -> list[str]:
    seen: set[str] = set()
    pending = [record_id]
    while pending:
        current = pending.pop()
        for relationship in loaded.relationships:
            if not isinstance(relationship, dict):
                continue
            if relationship.get("type") == "depends_on" and relationship.get("to") == current:
                source = relationship.get("from")
                if isinstance(source, str) and source not in seen:
                    seen.add(source)
                    pending.append(source)
    return sorted(seen)


def _foundation_ids(loaded: Loaded, record_id: str) -> set[str]:
    node = loaded.by_id.get(record_id)
    if node is None:
        return set()
    if node.get("type") == "Foundation":
        return {record_id}
    context = authority_context_id(node)
    if context and loaded.by_id.get(context, {}).get("type") == "Foundation":
        return {context}
    return set()


def pinned_realisations(loaded: Loaded, record_id: str, compatibility: str | None = None) -> list[str]:
    foundations = _foundation_ids(loaded, record_id)
    found = []
    for relationship in loaded.relationships:
        if not isinstance(relationship, dict) or relationship.get("type") != "references":
            continue
        if relationship.get("to") not in foundations:
            continue
        pin = relationship.get("pin") if isinstance(relationship.get("pin"), dict) else {}
        if compatibility is not None and pin.get("compatibility") != compatibility:
            continue
        source = relationship.get("from")
        if isinstance(source, str):
            found.append(source)
    return sorted(set(found))


def analyse_impact(loaded: Loaded, record_id: str, change_kind: str) -> dict:
    if record_id not in loaded.by_id:
        raise ServiceError("record.missing", "No record with that id; use find_records.", record_id)
    if change_kind not in {"internal", "contract", "revision"}:
        raise ServiceError("impact.kind", "change_kind must be internal, contract or revision.", record_id)
    owners = _owners(loaded)
    owner = owners.get(record_id, [None])[0]
    domains = sorted(node["id"] for node in loaded.nodes if isinstance(node, dict) and node.get("type") == "Domain")
    if change_kind == "internal":
        affected: list[str] = []
    elif change_kind == "contract":
        affected = explicit_dependants(loaded, record_id)
    else:
        affected = pinned_realisations(loaded, record_id, "exact")
    return {
        "record_id": record_id,
        "change_kind": change_kind,
        "affected": affected,
        "unaffected_domains": [domain for domain in domains if domain != owner],
        "pins_rewritten": False,
    }


def scope_report(loaded: Loaded) -> dict:
    from scl.model import structural_findings
    from scl.questions import question_findings

    structural = structural_findings(loaded)
    model = list(structural) + question_findings(loaded.root)
    by_id = loaded.by_id
    owners = _owners(loaded)
    domains = {node["id"]: [] for node in loaded.nodes if isinstance(node, dict) and node.get("type") == "Domain"}
    linkages = {node["id"]: [] for node in loaded.nodes if isinstance(node, dict) and node.get("type") == "Linkage"}
    for finding in structural:
        node = by_id.get(finding.record_id)
        if finding.rule.startswith("linkage.") or (node and node.get("type") == "Linkage"):
            if finding.record_id in linkages:
                linkages[finding.record_id].append(finding)
            continue
        for domain in owners.get(finding.record_id, []):
            if domain in domains:
                domains[domain].append(finding)
    return {"domains": domains, "linkages": linkages, "model": model}


def migration_plan(loaded: Loaded, target: str) -> dict:
    current = active_version(loaded)
    new_types = {"Foundation", "Realisation", "Domain", "Linkage"}
    blocking = sorted(
        node["id"] for node in loaded.nodes if isinstance(node, dict) and node.get("type") in new_types
    )
    if target not in {"2.0.0", "2.1.0"}:
        raise ServiceError("metamodel.identity", "Migration target must be 2.0.0 or 2.1.0.")
    rollback_blocked = target == "2.0.0" and bool(blocking) or (target == "2.1.0" and False)
    steps = [
        "This operation does not write. metamodel.json and imk.json are inside the signed snapshot.",
        "A person edits both version fields together and reviews that edit as trusted configuration.",
        "Record arrays are not rewritten. 2.0.0 records stay valid at 2.1.0.",
    ]
    if target == "2.0.0" and blocking:
        steps.append("Remove or retire 2.1.0-only records before returning the project to 2.0.0: " + ", ".join(blocking))
    return {
        "dry_run": True,
        "writes": False,
        "from_version": current,
        "target": target,
        "record_rewrite": False,
        "blocking_records": blocking if target == "2.0.0" else [],
        "rollback_blocked": bool(blocking) if current == "2.1.0" and target == "2.0.0" else rollback_blocked,
        "steps": steps,
        "rollback": [
            "Set imk.json and metamodel.json back together.",
            "Rollback is safe when blocking_records is empty.",
            "Do not delete historical records. Retirement still needs a same-type successor.",
        ],
    }


def classification_relative(root: Path, config: dict, model_location: str) -> str:
    raw = config.get("classification", "classification.json")
    if not isinstance(raw, str) or not raw.strip() or "\x00" in raw or "\\" in raw or raw.startswith("/"):
        raise ServiceError("storage.path", "Classification path must be a repository-relative file.")
    if contained_path(root, raw) is None:
        raise ServiceError("storage.path", "Classification path must stay inside the project.", raw)
    relative = Path(raw).as_posix()
    model = model_location.strip("/")
    if (
        relative in {"imk.json", "TRACEABILITY.md", "meta/open-questions.md"}
        or relative == ".scl"
        or relative.startswith(".scl/")
        or relative == model
        or relative.startswith(model + "/")
        or relative.startswith("docs/REQUIREMENTS-")
    ):
        raise ServiceError("storage.path", "Classification stays outside the semantic model and service state.", relative)
    return relative


def classification_digest(payload: bytes | None) -> str:
    return hashlib.sha256(payload if payload is not None else b"").hexdigest()


def _integer(value) -> bool:
    return type(value) is int


def _scope_applies(group: dict, record: dict, owners: dict[str, list[str]]) -> tuple[bool, str | None]:
    """AND across present dimensions, OR inside one dimension. Omitted means unrestricted."""
    for key in SCOPE_KEYS:
        if key not in group:
            continue
        values = group.get(key)
        if values is None or not isinstance(values, list):
            return False, f"{key} must be omitted or a list. Null is ambiguous and is not coerced."
        if any(not isinstance(item, str) or not item.strip() for item in values):
            return False, f"{key} entries must be non-empty strings."
        if len(values) == 0:
            return False, None
        if key == "entity_types" and record.get("type") not in values:
            return False, None
        if key == "domains" and not any(domain in values for domain in owners.get(record["id"], [])):
            return False, None
        if key == "realisations" and authority_context_id(record) not in values:
            return False, None
    return True, None


def classification_findings(document: dict, loaded: Loaded) -> list[Finding]:
    if not isinstance(document, dict) or set(document) - DOCUMENT_KEYS:
        return [Finding("classification.shape", "Classification needs groups and assignments, and no other keys.")]
    groups = document.get("groups")
    assignments = document.get("assignments")
    if not isinstance(groups, list) or not isinstance(assignments, list):
        return [Finding("classification.shape", "groups and assignments must be lists.")]
    findings: list[Finding] = []
    seen_groups: dict[str, dict] = {}
    allowed_types = {"Intent", "Outcome", "Model", "Requirement", "Actor", "System", "Policy", "Decision", "Project", "Foundation", "Realisation", "Domain", "Linkage"}
    known_domains = {node["id"] for node in loaded.nodes if node.get("type") == "Domain"}
    known_realisations = {node["id"] for node in loaded.nodes if node.get("type") == "Realisation"}
    for index, group in enumerate(groups):
        if not isinstance(group, dict) or set(group) - GROUP_KEYS or not {"id", "namespace", "name", "labels", "min", "max"} <= set(group):
            findings.append(Finding("classification.shape", f"Group {index} has missing or unknown keys.", str(index)))
            continue
        group_id = group.get("id")
        namespace = group.get("namespace")
        name = group.get("name")
        if not all(isinstance(item, str) and item.strip() for item in (group_id, namespace, name)):
            findings.append(Finding("classification.identity", f"Group {index} needs string id, namespace and name.", str(index)))
            continue
        if group_id != f"{namespace}.{name}" or "/" in group_id or " " in group_id:
            findings.append(Finding("classification.identity", "Group id must be namespace.name.", group_id))
        if group_id in seen_groups:
            findings.append(Finding("classification.identity", "Duplicate group id.", group_id))
        else:
            seen_groups[group_id] = group
        labels = group.get("labels")
        if (
            not isinstance(labels, list)
            or not all(isinstance(item, str) and item.strip() for item in labels)
            or len(set(labels)) != len(labels)
            or (not labels and group.get("max") != 0)
        ):
            findings.append(Finding("classification.vocabulary", "labels must be unique non-empty strings.", group_id))
        if not _integer(group.get("min")) or not _integer(group.get("max")) or group["min"] < 0 or group["max"] < group["min"] or group["max"] > 32:
            findings.append(Finding("classification.cardinality", "min and max must be integers with 0 <= min <= max <= 32.", group_id))
        for key, known in (("entity_types", allowed_types), ("domains", known_domains), ("realisations", known_realisations)):
            if key not in group:
                continue
            values = group.get(key)
            if values is None:
                findings.append(Finding("classification.scope", f"{key} is null. Omit it to leave the dimension unrestricted.", group_id))
                continue
            if not isinstance(values, list) or not all(isinstance(item, str) for item in values):
                findings.append(Finding("classification.scope", f"{key} must be a list of strings.", group_id))
                continue
            unknown = sorted({item for item in values if item not in known})
            if unknown:
                findings.append(Finding("classification.reference", f"Unknown {key}: {', '.join(unknown)}", group_id))
    owners = _owners(loaded)
    seen_assignments = set()
    for index, assignment in enumerate(assignments):
        if not isinstance(assignment, dict) or set(assignment) != ASSIGNMENT_KEYS:
            findings.append(Finding("classification.shape", f"Assignment {index} needs group, record and labels only.", str(index)))
            continue
        group_id = assignment.get("group")
        record_id = assignment.get("record")
        labels = assignment.get("labels")
        if not isinstance(group_id, str) or group_id not in seen_groups:
            findings.append(Finding("classification.reference", "Assignment group does not exist.", str(group_id)))
            continue
        group = seen_groups[group_id]
        if not isinstance(record_id, str) or record_id not in loaded.by_id:
            findings.append(Finding("classification.reference", "Assignment record does not exist.", str(record_id)))
            continue
        key = (group_id, record_id)
        if key in seen_assignments:
            findings.append(Finding("classification.assignment", "Duplicate assignment for this group and record.", record_id))
        seen_assignments.add(key)
        if not isinstance(labels, list) or not all(isinstance(item, str) for item in labels) or len(set(labels)) != len(labels):
            findings.append(Finding("classification.vocabulary", "Assignment labels must be unique strings.", record_id))
            continue
        unknown = sorted(set(labels) - set(group.get("labels") or []))
        if unknown:
            findings.append(Finding("classification.vocabulary", "Unknown labels: " + ", ".join(unknown), record_id))
        if _integer(group.get("min")) and _integer(group.get("max")) and not group["min"] <= len(labels) <= group["max"]:
            findings.append(Finding("classification.cardinality", "Label count is outside min and max.", record_id))
        applies, problem = _scope_applies(group, loaded.by_id[record_id], owners)
        if problem:
            findings.append(Finding("classification.scope", problem, group_id))
        elif not applies:
            findings.append(Finding("classification.scope", "Assignment is outside the group scope. An explicit empty scope matches nothing.", record_id))
    return sorted(findings, key=lambda item: (item.rule, item.record_id, item.message))
