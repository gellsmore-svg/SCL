"""Additive iomr-evolved 2.1.0 rules.

2.0.0 projects never reach this module from structural validation. These checks
do not grant approval, and a label is never an authorisation decision.
"""

from __future__ import annotations

import hashlib
import json
from copy import deepcopy
from pathlib import Path

from scl.contracts import ServiceError
from scl.domain import canonical
from scl.findings import Finding
from scl.model import Loaded, active_version, contained_path

STATEMENT_TYPES = {"premise", "observation", "definition", "inference", "hypothesis", "unknown"}
EPISTEMIC_KEYS = {"statement_type", "adoption", "warrants", "applicability", "roles", "attribution"}
WARRANT_KEYS = {"kind", "grounds", "rationale", "applicability", "target"}
WARRANT_KINDS = {"empirical", "deduction", "revelation", "demonstration", "coherence", "compatibility", "unresolved", "contrary"}
ADOPTION = {"adopted", "provisional", "undetermined", "rejected"}
POSITIVE_WARRANTS = {"empirical", "deduction", "revelation", "demonstration", "coherence"}
GROUNDED_WARRANTS = POSITIVE_WARRANTS | {"contrary"}
PIN_COMPATIBILITY = {"exact", "compatible"}
ORGANISATIONAL = {"Foundation", "Realisation", "Domain", "Linkage"}

GROUP_KEYS = {"id", "namespace", "name", "entity_types", "domains", "realisations", "labels", "min", "max"}
ASSIGNMENT_KEYS = {"group", "record", "labels"}
DOCUMENT_KEYS = {"groups", "assignments"}
SCOPE_KEYS = ("entity_types", "domains", "realisations")
CONTEXT_UNRESOLVED = ("The realisation context is not resolved and complete at the selected time. "
                      "No meaning from another time was used.")
_LIVE_WITHHELD = "Pinned revision is not available. The live record was not returned."
_LEGACY_LIMIT = (
    "Pinned revision is a legacy contract projection. Relationships and later fields were not in that snapshot. "
    "The live foundation was not returned."
)
_PIN_DISAGREE = "Referenced pins disagree on a shared record. The live record was not returned."
_WRONG_FOUNDATION = "Pinned revision does not contain the referenced foundation. The live record was not returned."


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


# Consumer edges name a foundation. They do not rewrite it.
_ORDINARY_REFERENCE = {"depends_on", "references", "owned_by", "belongs_to"}


def _resulting_node(node: dict, change: dict) -> dict:
    """Apply the same metadata merge as a committed update, without writing."""
    patch = change.get("patch")
    if not isinstance(patch, dict):
        return node
    updated = deepcopy(node)
    metadata_patch = patch.get("metadata") if isinstance(patch.get("metadata"), dict) else None
    for key, value in patch.items():
        if key != "metadata":
            updated[key] = value
    if metadata_patch is not None:
        metadata = dict(updated.get("metadata") or {})
        metadata.update(metadata_patch)
        updated["metadata"] = metadata
    return updated


def _relationship_rewrites_foundation(relationship: dict, nodes: dict) -> bool:
    """An incoming edge rewrites foundation meaning unless it is only a reference."""
    if not isinstance(relationship, dict):
        return False
    kind = relationship.get("type")
    if not isinstance(kind, str) or kind in _ORDINARY_REFERENCE:
        return False
    target = nodes.get(relationship.get("to"))
    return isinstance(target, dict) and foundation_governed(target, nodes)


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
        if not isinstance(node, dict):
            return None
        resulting = _resulting_node(node, change)
        was = foundation_governed(node, nodes)
        becomes = foundation_governed(resulting, nodes)
        if was != becomes:
            return (str(change.get("id")), "Moving a record into or out of foundation authority requires foundation_change. The flag does not approve the proposal.")
        if was:
            return (str(change.get("id")), "Changing a foundation record requires foundation_change. The flag does not approve the proposal.")
        return None
    if op == "add_relationship":
        relationship = change.get("relationship") if isinstance(change.get("relationship"), dict) else {}
        source = nodes.get(relationship.get("from"))
        if source and foundation_governed(source, nodes):
            return (str(relationship.get("from")), "A relationship from a foundation record requires foundation_change. The flag does not approve the proposal.")
        if _relationship_rewrites_foundation(relationship, nodes):
            return (str(relationship.get("to")), "A relationship that changes foundation meaning requires foundation_change. The flag does not approve the proposal.")
        return None
    if op == "remove_relationship":
        relationship = links.get(change.get("id"))
        if not isinstance(relationship, dict):
            return None
        source = nodes.get(relationship.get("from"))
        if source and foundation_governed(source, nodes):
            return (str(relationship.get("from")), "Removing a foundation relationship requires foundation_change. The flag does not approve the proposal.")
        if _relationship_rewrites_foundation(relationship, nodes):
            return (str(relationship.get("to")), "Removing a relationship that changes foundation meaning requires foundation_change. The flag does not approve the proposal.")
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


def extension_findings(loaded: Loaded, *, check_archives: bool = True) -> list[Finding]:
    findings: list[Finding] = []
    by_id = loaded.by_id
    findings.extend(_authority_findings(loaded, by_id))
    findings.extend(_duplicate_findings(loaded, by_id))
    findings.extend(_reference_findings(loaded, by_id))
    findings.extend(_domain_findings(loaded))
    findings.extend(_linkage_findings(loaded, by_id))
    findings.extend(_epistemic_findings(loaded, by_id))
    findings.extend(_context_findings(loaded))
    if check_archives:
        findings.extend(_pin_conflict_findings(loaded))
    findings.extend(projection_findings(loaded))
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
        # An ordinary reference needs no pin: time is chosen by the read.
        # A pin that is present is legacy data and must stay well formed
        # until it is migrated explicitly.
        if "pin" in relationship:
            pin = relationship.get("pin")
            if not isinstance(pin, dict) or set(pin) != {"revision", "compatibility"}:
                findings.append(Finding("realisation.pin", "A legacy pin needs pin.revision and pin.compatibility only.", record_id))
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
    """Linkage identity (OQ-003 candidate, now the default).

    One linkage per unordered endpoint set within one governing context, with
    its directed meanings inside. Distinct entity pairs in the same domains
    coexist. An exception needs distinct_meaning with a distinct_reason. A
    linkage of three or more endpoints must carry an irreducible relation;
    one whose relations are all pairwise is reducible. A Domain endpoint is a
    legacy shortcut unless domain_subject_reason says the domain itself is the
    subject. An endpoint with no owning domain is allowed (shared or
    domain-independent meaning) and is reported, not given a fictitious owner.
    """
    findings = []
    groups: dict[tuple[str, frozenset[str]], list[str]] = {}
    for node in loaded.nodes:
        if not isinstance(node, dict) or node.get("type") != "Linkage":
            continue
        record_id = str(node.get("id", ""))
        metadata = node.get("metadata") if isinstance(node.get("metadata"), dict) else {}
        endpoints = _linkage_endpoints(node)
        relations = metadata.get("relations")
        if endpoints is None or len(endpoints) < 2 or len(set(endpoints)) != len(endpoints):
            findings.append(Finding("linkage.shape", "A linkage needs two or more distinct endpoints.", record_id))
            endpoints = []
        if not isinstance(relations, list) or not relations:
            findings.append(Finding("linkage.shape", "A linkage needs at least one relation.", record_id))
            relations = []
        domain_endpoint = False
        for endpoint in endpoints:
            target = by_id.get(endpoint)
            if target is None:
                findings.append(Finding("linkage.endpoint", f"Endpoint {endpoint} is not in the model.", record_id))
                continue
            if target.get("type") == "Linkage":
                findings.append(Finding("linkage.endpoint", f"Endpoint {endpoint} is a linkage, not a member of the surface.", record_id))
            if target.get("type") == "Domain":
                domain_endpoint = True
            if target.get("status") == "retired":
                findings.append(Finding("linkage.endpoint", f"Endpoint {endpoint} is retired.", record_id))
        if domain_endpoint and not (_text(metadata.get("domain_subject_reason")) and len(metadata["domain_subject_reason"].strip()) >= 20):
            findings.append(Finding(
                "linkage.domain-endpoint",
                "A Domain endpoint is a legacy shortcut. Link the nearest semantic entities, or set domain_subject_reason "
                "(at least 20 characters) when the domain itself is the subject.",
                record_id,
            ))
        seen_meanings = set()
        irreducible = False
        for index, relation in enumerate(relations):
            if not isinstance(relation, dict):
                findings.append(Finding("linkage.relation", f"Relation {index} is not an object.", record_id))
                continue
            meaning = relation.get("meaning")
            rationale = relation.get("rationale")
            if not _text(meaning) or not _text(rationale) or len(rationale.strip()) < 20:
                findings.append(Finding("linkage.relation", f"Relation {index} needs a meaning and a rationale of at least 20 characters.", record_id))
            participants = relation.get("participants")
            if participants is None:
                if relation.get("from") not in endpoints or relation.get("to") not in endpoints or relation.get("from") == relation.get("to"):
                    findings.append(Finding("linkage.relation", f"Relation {index} needs two different endpoints of this linkage as from and to.", record_id))
                key = ("pair", relation.get("from"), relation.get("to"), meaning)
            else:
                if (
                    not isinstance(participants, list)
                    or len(participants) < 3
                    or len(set(map(str, participants))) != len(participants)
                    or not all(isinstance(item, str) and item in endpoints for item in participants)
                ):
                    findings.append(Finding(
                        "linkage.relation",
                        f"Relation {index} participants must be three or more distinct linkage endpoints. Two participants are a directed pair: use from and to.",
                        record_id,
                    ))
                else:
                    irreducible = True
                key = ("n-ary", frozenset(map(str, participants)) if isinstance(participants, list) else None, meaning)
            if key in seen_meanings:
                findings.append(Finding("linkage.relation", f"Relation {index} repeats a meaning already on this linkage.", record_id))
            seen_meanings.add(key)
        if len(endpoints) > 2 and relations and not irreducible:
            findings.append(Finding(
                "linkage.reducible",
                "Every relation on this linkage is pairwise. Express each pair as its own linkage; keep an n-ary linkage for meaning that no pair states.",
                record_id,
            ))
        if endpoints and not _acknowledged(node) and node.get("status") != "retired":
            groups.setdefault((authority_context_id(node), frozenset(endpoints)), []).append(record_id)
    for record_ids in groups.values():
        if len(record_ids) > 1:
            for record_id in sorted(record_ids):
                findings.append(Finding(
                    "linkage.pair",
                    "More than one linkage connects this endpoint set in one context. Merge their relations into one linkage, "
                    "or set distinct_meaning with a distinct_reason. plan_metamodel_migration lists the merge.",
                    record_id,
                ))
    return findings


def _linkage_groups(loaded: Loaded) -> dict[tuple[str, frozenset[str]], list[dict]]:
    groups: dict[tuple[str, frozenset[str]], list[dict]] = {}
    for node in loaded.nodes:
        if not isinstance(node, dict) or node.get("type") != "Linkage" or node.get("status") == "retired":
            continue
        endpoints = _linkage_endpoints(node)
        if endpoints is None or len(endpoints) < 2 or _acknowledged(node):
            continue
        groups.setdefault((authority_context_id(node), frozenset(endpoints)), []).append(node)
    return groups


def pair_linkage_report(loaded: Loaded) -> list[dict]:
    """Endpoint sets held by more than one linkage in one context."""
    report = []
    for (context, endpoints), nodes in sorted(_linkage_groups(loaded).items(), key=lambda item: (item[0][0], sorted(item[0][1]))):
        if len(nodes) > 1:
            report.append({"context": context, "endpoints": sorted(endpoints), "linkages": sorted(str(node.get("id")) for node in nodes)})
    return report


def linkage_migration(loaded: Loaded) -> dict:
    """Read-only plan. Duplicate endpoint sets merge into the first linkage by id;
    the others retire with it as successor. Domain shortcuts and reducible
    n-ary linkages need an author's decision and are listed for review."""
    merges, changes, review = [], [], []
    for (_context, _endpoints), nodes in sorted(_linkage_groups(loaded).items(), key=lambda item: (item[0][0], sorted(item[0][1]))):
        if len(nodes) < 2:
            continue
        ordered = sorted(nodes, key=lambda node: str(node.get("id")))
        keep, rest = ordered[0], ordered[1:]
        relations, seen = [], set()
        for node in ordered:
            for relation in (node.get("metadata") or {}).get("relations") or []:
                key = canonical(relation)
                if key not in seen:
                    seen.add(key)
                    relations.append(deepcopy(relation))
        flag = {"foundation_change": True} if foundation_governed(keep, loaded.by_id) else {}
        changes.append({"op": "update_record", "id": keep["id"], "patch": {"metadata": {"relations": relations}}, **flag})
        for node in rest:
            changes.append({
                "op": "retire_record", "id": node["id"], "superseded_by": keep["id"],
                "reason": f"Merged into {keep['id']}: one linkage per endpoint set in a context.",
                **({"foundation_change": True} if foundation_governed(node, loaded.by_id) else {}),
            })
        merges.append({"keep": keep["id"], "retire": [node["id"] for node in rest]})
    for node in loaded.nodes:
        if not isinstance(node, dict) or node.get("type") != "Linkage" or node.get("status") == "retired":
            continue
        metadata = node.get("metadata") if isinstance(node.get("metadata"), dict) else {}
        endpoints = _linkage_endpoints(node) or []
        if any(loaded.by_id.get(item, {}).get("type") == "Domain" for item in endpoints) and not _text(metadata.get("domain_subject_reason")):
            review.append({"id": node["id"], "issue": "domain-endpoint"})
        relations = metadata.get("relations") if isinstance(metadata.get("relations"), list) else []
        if len(endpoints) > 2 and relations and not any(isinstance(item, dict) and "participants" in item for item in relations):
            review.append({"id": node["id"], "issue": "reducible"})
    return {"merges": merges, "changes": changes, "review": review}


def linkage_surface(loaded: Loaded) -> list[dict]:
    """Domain surface derived from endpoint ownership. A domain endpoint is its own surface.

    An endpoint with no owning domain is listed under unowned; no owner is invented.
    """
    owners = _owners(loaded)
    by_id = loaded.by_id
    surface = []
    for node in loaded.nodes:
        if not isinstance(node, dict) or node.get("type") != "Linkage" or not isinstance(node.get("id"), str):
            continue
        endpoints = _linkage_endpoints(node) or []
        domains: set[str] = set()
        unowned = []
        for endpoint in endpoints:
            target = by_id.get(endpoint)
            if isinstance(target, dict) and target.get("type") == "Domain":
                domains.add(endpoint)
                continue
            owned = {owner for owner in owners.get(endpoint, []) if by_id.get(owner, {}).get("type") == "Domain"}
            domains |= owned
            if not owned:
                unowned.append(endpoint)
        metadata = node.get("metadata") if isinstance(node.get("metadata"), dict) else {}
        relations = metadata.get("relations")
        surface.append({
            "id": node["id"],
            "endpoints": list(endpoints),
            "domains": sorted(domains),
            "unowned": sorted(unowned),
            "relations": len(relations) if isinstance(relations, list) else 0,
        })
    return sorted(surface, key=lambda item: item["id"])


def _ground_ok(ground: str, loaded: Loaded) -> bool:
    if ground in loaded.by_id:
        return True
    if ":" not in ground:
        return False
    from scl.model import _evidence_finding, path_part

    sources = {item.get("alias"): item for item in loaded.sources if isinstance(item, dict) and isinstance(item.get("alias"), str)}
    return _evidence_finding(loaded.root, sources, ground, "", captured=loaded.captures.get(path_part(ground)),
                             check_anchor=ground.partition(":")[0] not in loaded.unchecked_sources) is None


def _epistemic_findings(loaded: Loaded, by_id: dict) -> list[Finding]:
    """Stable semantic dimensions with a uniform warrant collection (OQ-005 candidate).

    Current shape: statement_type, warrants (each with kind, grounds,
    rationale, optional applicability and target), optional adoption, applicability,
    namespaced roles and attribution. The earlier shape (warrant, optional
    warrants, free role) stays valid; plan_metamodel_migration maps it
    without loss. A citation listed as attribution (where the claim was
    asserted, such as a manuscript status row) is not positive grounds.
    """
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
        if isinstance(epistemic, dict) and "warrant" in epistemic:
            findings.extend(_legacy_epistemic_findings(epistemic, loaded, record_id))
            continue
        if not isinstance(epistemic, dict) or not {"statement_type", "warrants"} <= set(epistemic) or not set(epistemic) <= EPISTEMIC_KEYS:
            findings.append(Finding(
                "epistemic.shape",
                "epistemic needs statement_type and warrants; adoption, applicability, roles and attribution are optional.",
                record_id,
            ))
            continue
        if epistemic.get("statement_type") not in STATEMENT_TYPES or ("adoption" in epistemic and epistemic.get("adoption") not in ADOPTION):
            findings.append(Finding("epistemic.vocabulary", "statement_type or adoption is outside the candidate vocabulary.", record_id))
        if "applicability" in epistemic and not _text(epistemic["applicability"]):
            findings.append(Finding("epistemic.shape", "applicability must be a non-empty string.", record_id))
        roles = epistemic.get("roles", [])
        if not isinstance(roles, list) or not all(_namespaced(item) for item in roles) or len(set(map(str, roles))) != len(roles):
            findings.append(Finding(
                "epistemic.role",
                "roles are unique namespace:label strings. A namespace keeps consumer vocabulary out of the universal dimensions.",
                record_id,
            ))
        attribution = epistemic.get("attribution", [])
        if not isinstance(attribution, list) or not all(isinstance(item, str) for item in attribution):
            findings.append(Finding("epistemic.attribution", "attribution must be a list of record ids or citations.", record_id))
            attribution = []
        for item in attribution:
            if not _ground_ok(item, loaded):
                findings.append(Finding("epistemic.attribution", f"Attribution {item} is not a record or a resolvable citation.", record_id))
        warrants = epistemic.get("warrants")
        if not isinstance(warrants, list) or not warrants:
            findings.append(Finding(
                "epistemic.warrant",
                "warrants must be a non-empty list. Record an unresolved warrant when no grounds are known.",
                record_id,
            ))
            continue
        for index, warrant in enumerate(warrants):
            label = f"warrants[{index}]"
            findings.extend(_warrant_findings(warrant, loaded, record_id, label, current=True))
            if isinstance(warrant, dict) and warrant.get("kind") in POSITIVE_WARRANTS and isinstance(warrant.get("grounds"), list):
                for ground in warrant["grounds"]:
                    if isinstance(ground, str) and any(_same_location(ground, item) for item in attribution):
                        findings.append(Finding(
                            "epistemic.attribution",
                            f"{label} cites {ground}, which is listed as attribution. Where a claim was asserted is not proof of it.",
                            record_id,
                        ))
    return findings


def _legacy_epistemic_findings(epistemic: dict, loaded: Loaded, record_id: str) -> list[Finding]:
    allowed = {"statement_type", "warrant", "adoption", "warrants", "role", "applicability"}
    if not {"statement_type", "warrant"} <= set(epistemic) or not set(epistemic) <= allowed:
        return [Finding(
            "epistemic.shape",
            "The earlier epistemic shape needs statement_type and warrant; adoption, warrants, role and applicability are optional.",
            record_id,
        )]
    findings = []
    if epistemic.get("statement_type") not in STATEMENT_TYPES or ("adoption" in epistemic and epistemic.get("adoption") not in ADOPTION):
        findings.append(Finding("epistemic.vocabulary", "statement_type or adoption is outside the candidate vocabulary.", record_id))
    for key in ("role", "applicability"):
        if key in epistemic and not _text(epistemic.get(key)):
            findings.append(Finding("epistemic.shape", f"{key} must be a non-empty string. It is not a universal enum.", record_id))
    findings.extend(_warrant_findings(epistemic.get("warrant"), loaded, record_id, "warrant"))
    if "warrants" in epistemic:
        warrants = epistemic.get("warrants")
        if not isinstance(warrants, list) or not warrants:
            findings.append(Finding("epistemic.warrant", "warrants must be a non-empty list of warrant objects.", record_id))
        else:
            for index, warrant in enumerate(warrants):
                findings.extend(_warrant_findings(warrant, loaded, record_id, f"warrants[{index}]"))
    return findings


def _text(value) -> bool:
    return isinstance(value, str) and bool(value.strip())


def _namespaced(value) -> bool:
    if not isinstance(value, str) or ":" not in value:
        return False
    namespace, label = value.split(":", 1)
    return bool(namespace.strip()) and bool(label.strip()) and " " not in namespace


def _same_location(ground: str, attribution: str) -> bool:
    """Same record, or the same file with one anchor inside the other (a table and its row).

    Different passages of one manuscript are different locations.
    """
    if ground == attribution:
        return True
    if ":" not in ground or ":" not in attribution:
        return False
    ground_file, _sep, ground_anchor = ground.partition("#")
    cited_file, _sep, cited_anchor = attribution.partition("#")
    if ground_file != cited_file:
        return False
    return ground_anchor.startswith(cited_anchor) or cited_anchor.startswith(ground_anchor)


def _warrant_findings(warrant, loaded: Loaded, record_id: str, label: str, current: bool = False) -> list[Finding]:
    keys = set(warrant) if isinstance(warrant, dict) else set()
    if current:
        shaped = isinstance(warrant, dict) and {"kind", "grounds", "rationale"} <= keys <= WARRANT_KEYS
        message = f"{label} needs kind, grounds and rationale; applicability and target are optional."
    else:
        shaped = isinstance(warrant, dict) and keys == {"kind", "grounds"}
        message = f"{label} needs kind and grounds, and no other keys."
    if not shaped:
        return [Finding("epistemic.warrant", message, record_id)]
    findings = []
    kind = warrant.get("kind")
    grounds = warrant.get("grounds")
    if kind not in WARRANT_KINDS:
        findings.append(Finding("epistemic.vocabulary", f"{label} kind is outside the candidate vocabulary.", record_id))
    if current:
        if not _text(warrant.get("rationale")) or len(warrant["rationale"].strip()) < 20:
            findings.append(Finding("epistemic.warrant", f"{label} needs a rationale of at least 20 characters.", record_id))
        if "applicability" in warrant and not _text(warrant["applicability"]):
            findings.append(Finding("epistemic.warrant", f"{label} applicability must be a non-empty string.", record_id))
        if "target" in warrant and warrant["target"] not in loaded.by_id:
            findings.append(Finding("epistemic.warrant", f"{label} target is not a record.", record_id))
    if not isinstance(grounds, list) or not all(isinstance(item, str) for item in grounds):
        findings.append(Finding("epistemic.grounds", f"{label} grounds must be a list of strings.", record_id))
        return findings
    if kind in GROUNDED_WARRANTS and not grounds:
        findings.append(Finding(
            "epistemic.grounds",
            f"{label} needs at least one ground. Compatibility and unresolved may be empty. Contrary evidence is not positive support.",
            record_id,
        ))
    for ground in grounds:
        if not _ground_ok(ground, loaded):
            findings.append(Finding("epistemic.grounds", f"Ground {ground} is not a record or a resolvable citation.", record_id))
    return findings


def _warrant_references(epistemic) -> list[str]:
    if not isinstance(epistemic, dict):
        return []
    warrants = []
    if isinstance(epistemic.get("warrant"), dict):
        warrants.append(epistemic["warrant"])
    if isinstance(epistemic.get("warrants"), list):
        warrants.extend(item for item in epistemic["warrants"] if isinstance(item, dict))
    found = []
    for warrant in warrants:
        grounds = warrant.get("grounds") if isinstance(warrant.get("grounds"), list) else []
        found.extend(item for item in grounds if isinstance(item, str) and ":" not in item)
        if isinstance(warrant.get("target"), str):
            found.append(warrant["target"])
    return found


def semantic_references(loaded: Loaded) -> list[tuple[str, str]]:
    """(dependent, depended-on) pairs carried in metadata: warrant grounds and targets, linkage endpoints."""
    pairs = []
    for node in loaded.nodes:
        if not isinstance(node, dict) or not isinstance(node.get("id"), str):
            continue
        metadata = node.get("metadata") if isinstance(node.get("metadata"), dict) else {}
        for target in _warrant_references(metadata.get("epistemic")):
            if target != node["id"]:
                pairs.append((node["id"], target))
        if node.get("type") == "Linkage":
            for endpoint in _linkage_endpoints(node) or []:
                pairs.append((node["id"], endpoint))
    return pairs


def epistemic_migration(loaded: Loaded) -> dict:
    """Lossless map of the earlier shape to the uniform collection. Read-only.

    warrant then warrants become one warrants list in that order; each gets a
    rationale stating it was migrated, so nothing is invented about its grounds.
    A free role becomes roles ["source:<role>"], preserving source terminology.
    """
    changes, records = [], []
    for node in loaded.nodes:
        if not isinstance(node, dict):
            continue
        metadata = node.get("metadata") if isinstance(node.get("metadata"), dict) else {}
        epistemic = metadata.get("epistemic")
        if not isinstance(epistemic, dict) or "warrant" not in epistemic:
            continue
        old = [epistemic["warrant"]] + list(epistemic.get("warrants") or [])
        migrated = {key: deepcopy(epistemic[key]) for key in ("statement_type", "adoption", "applicability") if key in epistemic}
        migrated["warrants"] = [
            {**deepcopy(item), "rationale": "Migrated without change from the earlier epistemic shape; review the rationale."}
            if isinstance(item, dict) else deepcopy(item)
            for item in old
        ]
        if _text(epistemic.get("role")):
            migrated["roles"] = ["source:" + epistemic["role"].strip()]
        record_id = node.get("id")
        records.append(record_id)
        change = {"op": "update_record", "id": record_id, "patch": {"metadata": {"epistemic": migrated}}}
        if foundation_governed(node, loaded.by_id):
            change["foundation_change"] = True
        changes.append(change)
    return {"records": records, "changes": changes}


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


# The semantic projection is owned by the project's metamodel.json
# (`semantic_projection`). The writer, the reader, validation, the local
# revision and impact comparison all use it; there is no second field list.
PROJECTION_KEY = "semantic_projection"
CONTRACT_FORMAT = "scl-contract-v1"      # earlier global snapshot; still readable
FOUNDATION_FORMAT = "scl-foundation-v2"  # one logical foundation per revision
_SOURCE_DIGESTS: dict[tuple, str | None] = {}


def _projection_shape_ok(block) -> bool:
    if not isinstance(block, dict) or not isinstance(block.get("version"), str):
        return False
    record, metadata, relationship = block.get("record"), block.get("metadata"), block.get("relationship")
    if not all(isinstance(part, dict) for part in (record, metadata, relationship)):
        return False
    for part in (record, metadata, relationship):
        if not isinstance(part.get("semantic"), list) or not isinstance(part.get("operational"), dict):
            return False
    retirement = record.get("retirement")
    aliases = metadata.get("aliases", {})
    return isinstance(retirement, dict) and isinstance(aliases, dict)


def semantic_projection(loaded: Loaded) -> dict | None:
    meta = loaded.metamodel if isinstance(loaded.metamodel, dict) else {}
    block = meta.get(PROJECTION_KEY)
    return block if _projection_shape_ok(block) else None


def projection_identity(projection: dict) -> dict:
    return {"version": projection["version"], "digest": hashlib.sha256(canonical(projection)).hexdigest()}


def project_record(node: dict, projection: dict) -> dict:
    """The meaning of one record under the projection. Operational fields are omitted.

    Retirement is kept because it changes available meaning; other status
    values are delivery progress. A deprecated alias (metadata.statement)
    that equals its target is redundant and omitted; a divergent one is kept
    so it is never silently lost, and validation asks for review.
    """
    record_rules, metadata_rules = projection["record"], projection["metadata"]
    item = {key: deepcopy(node[key]) for key in record_rules["semantic"] if key in node}
    retirement = record_rules["retirement"]
    if node.get(retirement.get("field")) == retirement.get("value"):
        item["retired"] = True
    metadata = node.get("metadata") if isinstance(node.get("metadata"), dict) else {}
    meaning = {key: deepcopy(metadata[key]) for key in metadata_rules["semantic"] if key in metadata}
    for alias, target in metadata_rules.get("aliases", {}).items():
        if alias in metadata and metadata[alias] != node.get(target):
            meaning[alias] = deepcopy(metadata[alias])
    if meaning:
        item["metadata"] = meaning
    return item


def project_relationship(relationship: dict, projection: dict) -> dict:
    return {key: deepcopy(relationship[key]) for key in projection["relationship"]["semantic"] if key in relationship}


def projection_findings(loaded: Loaded) -> list[Finding]:
    """2.1.0 only: every field is semantic or operational; aliases agree with their target."""
    if active_version(loaded) != "2.1.0":
        return []
    projection = semantic_projection(loaded)
    if projection is None:
        if any(isinstance(node, dict) and foundation_governed(node, loaded.by_id) for node in loaded.nodes):
            meta = loaded.metamodel if isinstance(loaded.metamodel, dict) else {}
            if PROJECTION_KEY in meta:
                # The add-only patch cannot replace an existing member; do not
                # direct owners to a planner that will refuse.
                return [Finding(
                    "projection.unusable",
                    "metamodel.json has a semantic_projection member that is not usable, so foundation meaning cannot "
                    "be revisioned. The governed patch only adds a missing projection; replacing an existing member "
                    "needs a designed metamodel review.",
                )]
            return [Finding(
                "projection.missing",
                "metamodel.json has no usable semantic_projection, so foundation meaning cannot be revisioned. "
                "Use plan_metamodel_migration to assess the governed projection patch.",
            )]
        return []
    findings = []
    record_known = set(projection["record"]["semantic"]) | set(projection["record"]["operational"])
    metadata_rules = projection["metadata"]
    metadata_known = set(metadata_rules["semantic"]) | set(metadata_rules["operational"]) | set(metadata_rules.get("aliases", {}))
    relationship_known = set(projection["relationship"]["semantic"]) | set(projection["relationship"]["operational"])
    for node in loaded.nodes:
        if not isinstance(node, dict):
            continue
        record_id = str(node.get("id", ""))
        for key in sorted(set(node) - record_known):
            findings.append(Finding("projection.unclassified", f"Record field {key} is neither semantic nor operational in semantic_projection.", record_id))
        metadata = node.get("metadata") if isinstance(node.get("metadata"), dict) else {}
        for key in sorted(set(metadata) - metadata_known):
            findings.append(Finding("projection.unclassified", f"metadata.{key} is neither semantic nor operational in semantic_projection.", record_id))
        for alias, target in metadata_rules.get("aliases", {}).items():
            if alias in metadata and metadata[alias] != node.get(target):
                findings.append(Finding(
                    "projection.alias",
                    f"metadata.{alias} differs from {target}. {target} is the authoritative field; review which wording states the meaning. Migration does not choose.",
                    record_id,
                ))
    for relationship in loaded.relationships:
        if not isinstance(relationship, dict):
            continue
        for key in sorted(set(relationship) - relationship_known):
            findings.append(Finding("projection.unclassified", f"Relationship field {key} is neither semantic nor operational in semantic_projection.", str(relationship.get("id", ""))))
    return findings


def alias_migration(loaded: Loaded) -> dict:
    """Equal alias duplicates are safe to drop; divergent ones need review. Read-only."""
    projection = semantic_projection(loaded)
    safe, review = [], []
    aliases = projection["metadata"].get("aliases", {}) if projection else {"statement": "description"}
    for node in loaded.nodes:
        if not isinstance(node, dict):
            continue
        metadata = node.get("metadata") if isinstance(node.get("metadata"), dict) else {}
        for alias, target in aliases.items():
            if alias not in metadata:
                continue
            (safe if metadata[alias] == node.get(target) else review).append({"id": node.get("id"), "field": f"metadata.{alias}", "target": target})
    changes = [
        {"op": "update_record", "id": item["id"], "patch": {"metadata": {item["field"].split(".", 1)[1]: None}},
         **({"foundation_change": True} if foundation_governed(loaded.by_id.get(item["id"], {}), loaded.by_id) else {})}
        for item in safe
    ]
    return {"safe": safe, "review": review, "changes": changes}


def _node_foundation(node: dict, record_id: str, by_id: dict) -> str | None:
    """The logical foundation a live record belongs to, if any."""
    if node.get("type") == "Foundation":
        return record_id
    context = authority_context_id(node)
    if context and by_id.get(context, {}).get("type") == "Foundation":
        return context
    authority = authority_block(node) or {}
    if authority.get("kind") == "foundation" and context:
        return context
    return None


def _cited_aliases(records: dict) -> set[str]:
    """Source aliases cited by evidence or by warrant grounds (alias:path#anchor)."""
    cited: set[str] = set()

    def visit(value):
        if isinstance(value, str) and ":" in value and not value.startswith(("http:", "https:")):
            cited.add(value.split(":", 1)[0])
        elif isinstance(value, list):
            for entry in value:
                visit(entry)
        elif isinstance(value, dict):
            for key, entry in value.items():
                if key in {"grounds", "evidence", "warrant", "warrants"}:
                    visit(entry)

    for record in records.values():
        metadata = record.get("metadata") if isinstance(record.get("metadata"), dict) else {}
        visit(metadata.get("evidence"))
        epistemic = metadata.get("epistemic")
        if isinstance(epistemic, dict):
            visit(epistemic)
    return cited


def _file_digest(root: Path, relative: str, captures: dict | None = None) -> str | None:
    if captures and relative in captures and isinstance(captures[relative], str):
        return hashlib.sha256(captures[relative].encode("utf-8")).hexdigest()
    path = contained_path(root, relative)
    try:
        if path is None or (root / relative).is_symlink() or not path.is_file():
            return None
        stat = path.stat()
        key = (str(path), stat.st_ino, stat.st_ctime_ns, stat.st_mtime_ns, stat.st_size)
        if key not in _SOURCE_DIGESTS:
            _SOURCE_DIGESTS[key] = hashlib.sha256(path.read_bytes()).hexdigest()
        return _SOURCE_DIGESTS[key]
    except OSError:
        return None


def _git_digest(root: Path, ref: str, relative: str) -> str | None:
    """Bytes of an immutable git object, when the ref names one. Never the working file."""
    import subprocess

    if not ref or ref.startswith("-") or relative.startswith("-"):
        return None
    try:
        completed = subprocess.run(
            ["git", "-C", str(root), "cat-file", "blob", f"{ref}:{relative}"],
            capture_output=True, check=False, timeout=20,
        )
    except (OSError, subprocess.SubprocessError):
        return None
    if completed.returncode != 0:
        return None
    return hashlib.sha256(completed.stdout).hexdigest()


def _git_bytes(root: Path, ref: str, relative: str) -> bytes | None:
    """Bytes of an explicit git object, when the source names a ref. Never the working file."""
    import subprocess

    if not ref or ref.startswith("-") or relative.startswith("-"):
        return None
    try:
        completed = subprocess.run(["git", "-C", str(root), "cat-file", "blob", f"{ref}:{relative}"],
                                   capture_output=True, check=False, timeout=20)
    except (OSError, subprocess.SubprocessError):
        return None
    return completed.stdout if completed.returncode == 0 else None


def selected_source_text(loaded: Loaded, time: dict) -> tuple[dict[str, str], dict[str, str]]:
    """Select text against declared or recorded digests and disclose unavailable evidence."""
    captures: dict[str, str] = {}
    not_checked: dict[str, str] = {}
    for source in loaded.sources:
        if not isinstance(source, dict) or not isinstance(source.get("path"), str) or not isinstance(source.get("alias"), str):
            continue
        if time.get("mode") != "as_of" and not isinstance(source.get("sha256"), str):
            continue
        alias, path = source["alias"], source["path"]
        selected = selected_source(loaded, alias, time, include_bytes=True)
        payload = selected.get("bytes")
        if payload is not None:
            try:
                text = payload.decode("utf-8")
                if path in captures and captures[path] != text:
                    not_checked[alias] = "the selected source path has conflicting bytes"
                else:
                    captures[path] = text
                continue
            except UnicodeError:
                pass
        not_checked[alias] = ("no digest was recorded for this source at that time" if selected["status"] == "unrecorded"
                              else "the selected source bytes are not available as UTF-8")
    return captures, not_checked


def historical_structural_findings(loaded: Loaded, time: dict) -> tuple[list[Finding], dict[str, str]]:
    """structural_findings against the source bytes of the selected time."""
    from dataclasses import replace
    from scl.model import structural_findings

    captures, not_checked = selected_source_text(loaded, time)
    view = replace(loaded, captures={**loaded.captures, **captures}, unchecked_sources=set(not_checked))
    return structural_findings(view), not_checked


def source_status(root: Path, source: dict) -> str:
    """verified (working file), verified-git (immutable ref), changed, unavailable or undigested."""
    expected = source.get("sha256")
    path = source.get("path")
    if not isinstance(path, str):
        return "unavailable"
    if not isinstance(expected, str):
        return "undigested"
    current = _file_digest(root, path)
    if current == expected:
        return "verified"
    ref = source.get("ref")
    if isinstance(ref, str) and _git_digest(root, ref, path) == expected:
        return "verified-git"
    return "changed" if current is not None else "unavailable"


def foundation_contract(loaded: Loaded, foundation_id: str, projection: dict) -> dict:
    """The complete semantic revision of one logical foundation.

    Records are that foundation's records under the projection. Edges are the
    ones leaving them: a consumer's depends_on, pin or selection is not
    foundation meaning. Endpoints record the identity, type and retirement of
    each edge target outside the foundation, not its authority, so a consumer
    moving its own record does not change this revision. Cited sources carry
    the SHA-256 of their bytes; the bytes are not copied.
    """
    by_id = loaded.by_id
    records = {}
    for node in loaded.nodes:
        record_id = node.get("id") if isinstance(node, dict) else None
        if isinstance(record_id, str) and record_id and _node_foundation(node, record_id, by_id) == foundation_id:
            records[record_id] = project_record(node, projection)
    relationships = []
    endpoints: dict[str, dict] = {}
    retirement = projection["record"]["retirement"]
    for relationship in loaded.relationships:
        if not isinstance(relationship, dict) or relationship.get("from") not in records:
            continue
        relationships.append(project_relationship(relationship, projection))
        target = relationship.get("to")
        if isinstance(target, str) and target not in records:
            node = by_id.get(target)
            if isinstance(node, dict):
                info = {"id": target, "type": node.get("type")}
                if node.get(retirement.get("field")) == retirement.get("value"):
                    info["retired"] = True
            else:
                info = {"id": target, "missing": True}
            endpoints[target] = info
    # Linkage endpoints and warrant references are meaning too: record the
    # identity of each one outside this foundation, as for edge targets.
    for record_id, record in records.items():
        node = by_id.get(record_id, {})
        metadata = node.get("metadata") if isinstance(node.get("metadata"), dict) else {}
        referenced = list(_warrant_references(metadata.get("epistemic")))
        if node.get("type") == "Linkage":
            referenced.extend(_linkage_endpoints(node) or [])
        for target in referenced:
            if target in records or target in endpoints:
                continue
            other = by_id.get(target)
            if isinstance(other, dict):
                info = {"id": target, "type": other.get("type")}
                if other.get(retirement.get("field")) == retirement.get("value"):
                    info["retired"] = True
            else:
                info = {"id": target, "missing": True}
            endpoints[target] = info
    sources = []
    cited = _cited_aliases(records)
    for source in loaded.sources:
        if isinstance(source, dict) and source.get("alias") in cited:
            entry = {key: source.get(key) for key in ("alias", "path", "ref")}
            path = source.get("path")
            entry["sha256"] = _file_digest(loaded.root, path, loaded.captures) if isinstance(path, str) else None
            sources.append(entry)
    relationships.sort(key=lambda item: (str(item.get("id", "")), canonical(item)))
    sources.sort(key=lambda item: str(item.get("alias", "")))
    return {
        "format": FOUNDATION_FORMAT,
        "foundation": foundation_id,
        "projection": projection_identity(projection),
        "records": dict(sorted(records.items())),
        "relationships": relationships,
        "endpoints": dict(sorted(endpoints.items())),
        "sources": sources,
    }


def current_foundation_revision(loaded: Loaded, foundation_id: str) -> str | None:
    """Digest of a foundation's current meaning. Read-only; pinning it mints the file."""
    projection = semantic_projection(loaded)
    if projection is None or active_version(loaded) != "2.1.0":
        return None
    return hashlib.sha256(canonical(foundation_contract(loaded, foundation_id, projection))).hexdigest()


def _revision_aliased(root: Path, revision: str) -> bool:
    current = root
    for part in ("revisions", f"{revision}.json"):
        current = current / part
        if current.is_symlink():
            return True
    return False


def resolve_revision(root: Path, revision: str) -> tuple[dict | None, str | None, str | None]:
    """Return (document, rule, message).

    A missing or non-address revision is (None, None, None). An untrustworthy
    file returns a rule and no document. This function does not write and does
    not return the live model.
    """
    if not isinstance(revision, str) or len(revision) != 64 or any(ch not in "0123456789abcdef" for ch in revision):
        return None, None, None
    path = root / "revisions" / f"{revision}.json"
    if _revision_aliased(root, revision):
        return None, "revision.alias", "Pinned revision path is a symlink. The live record was not returned."
    if not path.is_file():
        return None, None, None
    try:
        payload = path.read_bytes()
    except OSError:
        return None, "revision.unavailable", "Pinned revision could not be read. The live record was not returned."
    if hashlib.sha256(payload).hexdigest() != revision:
        return None, "revision.corrupt", "Pinned revision bytes do not match its content address. The live record was not returned."
    try:
        document = json.loads(payload.decode("utf-8"))
    except (UnicodeError, json.JSONDecodeError):
        return None, "revision.shape", "Pinned revision is not UTF-8 JSON. The live record was not returned."
    if not isinstance(document, dict):
        return None, "revision.shape", "Pinned revision envelope is not an object. The live record was not returned."
    records = document.get("records")
    if not isinstance(records, dict) or not all(isinstance(key, str) and isinstance(value, dict) for key, value in records.items()):
        return None, "revision.shape", "Pinned revision records are not an object of records. The live record was not returned."
    for key, record in records.items():
        if record.get("id") != key:
            return None, "revision.identity", "Pinned revision record identity does not match its key. The live record was not returned."
    embedded = document.get("revision")
    if embedded is not None and embedded != revision:
        return None, "revision.identity", "Pinned revision envelope identity does not match its content address. The live record was not returned."
    if document.get("format") not in (None, CONTRACT_FORMAT, FOUNDATION_FORMAT):
        return None, "revision.shape", "Pinned revision format is not a known contract envelope. The live record was not returned."
    if document.get("format") == FOUNDATION_FORMAT:
        problem = _foundation_envelope_problem(document)
        if problem:
            return None, problem[0], problem[1]
    document["legacy"] = document.get("format") is None
    return document, None, None


def _foundation_envelope_problem(document: dict) -> tuple[str, str] | None:
    """A per-foundation revision names its foundation, projection, edges, endpoints and sources."""
    withheld = " The live record was not returned."
    foundation = document.get("foundation")
    projection = document.get("projection")
    if not isinstance(foundation, str) or not foundation:
        return "revision.shape", "Foundation revision does not name its foundation." + withheld
    if not isinstance(projection, dict) or not isinstance(projection.get("version"), str) or not isinstance(projection.get("digest"), str):
        return "revision.shape", "Foundation revision does not name its semantic projection." + withheld
    if not isinstance(document.get("relationships"), list) or not isinstance(document.get("endpoints"), dict) or not isinstance(document.get("sources"), list):
        return "revision.shape", "Foundation revision envelope is incomplete." + withheld
    records = document["records"]
    anchor = records.get(foundation)
    if not isinstance(anchor, dict) or anchor.get("type") != "Foundation":
        return "revision.identity", "Foundation revision does not contain its own Foundation record." + withheld
    for record_id, record in records.items():
        if _record_foundation(record, record_id) != foundation:
            return "revision.identity", "Foundation revision holds a record of another context." + withheld
    for relationship in document["relationships"]:
        if not isinstance(relationship, dict) or relationship.get("from") not in records:
            return "revision.identity", "Foundation revision holds an edge that does not leave the foundation." + withheld
    return None


def revision_records(root: Path, revision: str) -> dict | None:
    document, rule, _message = resolve_revision(root, revision)
    if rule or document is None:
        return None
    records = document.get("records")
    return records if isinstance(records, dict) else None


def _pin_revision(loaded: Loaded, realisation_id: str, record_id: str) -> str | None:
    foundations = _foundation_ids(loaded, record_id)
    for relationship in loaded.relationships:
        if not isinstance(relationship, dict) or relationship.get("type") != "references":
            continue
        if relationship.get("from") != realisation_id or relationship.get("to") not in foundations:
            continue
        pin = relationship.get("pin") if isinstance(relationship.get("pin"), dict) else {}
        revision = pin.get("revision")
        if isinstance(revision, str) and revision.strip():
            return revision
    return None


def _touching_edges(document: dict, record_id: str) -> list:
    relationships = document.get("relationships") if isinstance(document.get("relationships"), list) else []
    return [item for item in relationships if isinstance(item, dict) and (item.get("from") == record_id or item.get("to") == record_id)]


def _views_match(stored_document: dict, loaded: Loaded, record_id: str) -> bool | None:
    """True or False for a per-foundation revision; None when only a partial comparison is possible.

    A per-foundation revision is compared with the live revision of the same
    foundation under its projection: the record and the edges leaving it. An
    earlier global snapshot or a legacy file stored a narrower projection, so a
    field-by-field match there is reported as unknown, never as unchanged.
    """
    stored_records = stored_document.get("records") if isinstance(stored_document.get("records"), dict) else {}
    stored = stored_records.get(record_id)
    if not isinstance(stored, dict):
        return False
    projection = semantic_projection(loaded)
    live_node = loaded.by_id.get(record_id)
    if stored_document.get("format") == FOUNDATION_FORMAT:
        if projection is None or projection_identity(projection) != stored_document.get("projection"):
            return None
        live = foundation_contract(loaded, stored_document["foundation"], projection)
        if live["records"].get(record_id) != stored:
            return False
        leaving = lambda document: [item for item in document["relationships"] if item.get("from") == record_id]
        return leaving(live) == leaving(stored_document)
    if not isinstance(live_node, dict) or projection is None:
        return False
    live_item = project_record(live_node, projection)
    flat = dict(live_item.get("metadata", {}))
    flat.update({key: value for key, value in live_item.items() if key != "metadata"})
    if all(stored.get(key) in (flat.get(key), live_item.get(key)) for key in stored):
        return None
    return False


def _pinned_view(loaded: Loaded, realisation_id: str, record_id: str) -> tuple[dict | None, str | None]:
    """Return (document, problem). A missing snapshot is (None, None). A bad file is (None, rule)."""
    revision = _pin_revision(loaded, realisation_id, record_id)
    if revision is None:
        return None, None
    document, rule, _message = resolve_revision(loaded.root, revision)
    if rule:
        return None, rule
    return document, None


def _context_selection(node: dict) -> str:
    metadata = node.get("metadata") if isinstance(node.get("metadata"), dict) else {}
    selection = metadata.get("context_selection", "closure")
    if selection in {"closure", "foundation"}:
        return selection
    return ""


def _context_findings(loaded: Loaded) -> list[Finding]:
    findings = []
    for node in loaded.nodes:
        if not isinstance(node, dict) or node.get("type") != "Realisation":
            continue
        metadata = node.get("metadata") if isinstance(node.get("metadata"), dict) else {}
        if "context_selection" not in metadata:
            continue
        if metadata.get("context_selection") not in {"closure", "foundation"}:
            findings.append(Finding(
                "realisation.context",
                "context_selection must be closure or foundation.",
                str(node.get("id", "")),
            ))
    return findings


def _referenced_revisions(loaded: Loaded, realisation_id: str) -> list[str]:
    revisions = []
    for relationship in loaded.relationships:
        if not isinstance(relationship, dict) or relationship.get("type") != "references":
            continue
        if relationship.get("from") != realisation_id:
            continue
        pin = relationship.get("pin") if isinstance(relationship.get("pin"), dict) else {}
        revision = pin.get("revision")
        if isinstance(revision, str) and revision.strip():
            revisions.append(revision)
    return revisions


def _foundation_pins(loaded: Loaded, realisation_id: str) -> list[tuple[str, str]]:
    """(foundation id, revision) for each references pin on this realisation."""
    found = []
    for relationship in loaded.relationships:
        if not isinstance(relationship, dict) or relationship.get("type") != "references":
            continue
        if relationship.get("from") != realisation_id:
            continue
        target = relationship.get("to")
        pin = relationship.get("pin") if isinstance(relationship.get("pin"), dict) else {}
        revision = pin.get("revision")
        if isinstance(target, str) and isinstance(revision, str) and revision.strip():
            found.append((target, revision))
    return found


def _record_foundation(item: dict, record_id: str) -> str | None:
    """Foundation of a stored record: flat authority (v1) or metadata.authority (v2)."""
    if item.get("type") == "Foundation":
        return record_id
    authority = item.get("authority") if isinstance(item.get("authority"), dict) else None
    if authority is None:
        metadata = item.get("metadata") if isinstance(item.get("metadata"), dict) else {}
        authority = metadata.get("authority") if isinstance(metadata.get("authority"), dict) else {}
    context = authority.get("context")
    if authority.get("kind") == "foundation" and isinstance(context, str):
        return context
    return None


def _live_local_ids(loaded: Loaded, realisation_id: str) -> set[str]:
    """Current local records of this realisation. Foundation records are excluded."""
    found = set()
    for record_id, item in loaded.by_id.items():
        if not isinstance(record_id, str) or not isinstance(item, dict):
            continue
        if foundation_governed(item, loaded.by_id):
            continue
        if authority_context_id(item) == realisation_id:
            found.add(record_id)
    return found


def _owners_from_edges(edges: list) -> dict[str, list[str]]:
    owners: dict[str, list[str]] = {}
    for relationship in edges:
        if isinstance(relationship, dict) and relationship.get("type") == "owned_by":
            owners.setdefault(str(relationship.get("from")), []).append(str(relationship.get("to")))
    return owners


def _local_edges(loaded: Loaded, local: set[str]) -> list:
    """Live edges authored by this realisation: those leaving one of its local records."""
    return [
        relationship for relationship in loaded.relationships
        if isinstance(relationship, dict) and relationship.get("from") in local
    ]


def _local_revision(loaded: Loaded, local: set[str]) -> str:
    """Digest of the local baseline under the same projection as foundation meaning.

    A foundation edit does not change it; a local semantic edit does. Without a
    projection every byte of the local records counts, which over-reports change
    rather than hiding it.
    """
    projection = semantic_projection(loaded)
    if projection is None:
        records = {record_id: loaded.by_id[record_id] for record_id in sorted(local)}
        edges = sorted(_local_edges(loaded, local), key=canonical)
    else:
        records = {record_id: project_record(loaded.by_id[record_id], projection) for record_id in sorted(local)}
        edges = sorted((project_relationship(item, projection) for item in _local_edges(loaded, local)), key=canonical)
    return hashlib.sha256(canonical({"records": records, "relationships": edges})).hexdigest()


def _view_identity(realisation_id: str, selection: str, pins: list[tuple[str, str]], local_revision: str) -> str:
    """Composed context identity: realisation, selection, foundation pins and local baseline."""
    return hashlib.sha256(canonical({
        "realisation": realisation_id,
        "selection": selection,
        "pins": sorted([list(item) for item in pins]),
        "local": local_revision,
    })).hexdigest()


def _incomplete_view(
    loaded: Loaded, realisation_id: str, local: set[str], pins: list[tuple[str, str]],
    rule: str, message: str, status: str, selection: str = "",
) -> dict:
    local_revision = _local_revision(loaded, local)
    local_edges = _local_edges(loaded, local)
    return {
        "realisation": realisation_id,
        "selection": selection,
        "status": status,
        "rule": rule,
        "message": message,
        "ids": set(local),
        "local": set(local),
        "records": {},
        "bodies": {record_id: loaded.by_id[record_id] for record_id in local},
        "endpoints": {},
        "edges": local_edges,
        "owners": _owners_from_edges(local_edges),
        "revisions": [revision for _foundation, revision in pins],
        "pins": {foundation: revision for foundation, revision in pins},
        "local_revision": local_revision,
        "identity": _view_identity(realisation_id, selection, pins, local_revision),
        "unavailable": [],
        "complete": False,
    }


def _foundation_slice(document: dict, foundation_id: str) -> tuple[dict, list, dict]:
    """Records, edges and endpoints that belong to one foundation inside a contract.

    Edges are the foundation's own: they leave one of its records. A consumer
    edge stored in the snapshot (a realisation's depends_on into the foundation)
    is not foundation meaning; the consumer's live local baseline supplies it.
    """
    stored = document.get("records") if isinstance(document.get("records"), dict) else {}
    records = {}
    for record_id, item in stored.items():
        if isinstance(record_id, str) and isinstance(item, dict) and _record_foundation(item, record_id) == foundation_id:
            records[record_id] = item
    record_ids = set(records)
    edges = []
    for relationship in document.get("relationships") or []:
        if isinstance(relationship, dict) and relationship.get("from") in record_ids:
            edges.append(relationship)
    stored_endpoints = document.get("endpoints") if isinstance(document.get("endpoints"), dict) else {}
    endpoints = {}
    for relationship in edges:
        end = relationship.get("to")
        info = stored_endpoints.get(end)
        if isinstance(end, str) and end not in record_ids and isinstance(info, dict):
            endpoints[end] = info
    return records, edges, endpoints


def _remember(found: dict, key: str, value: dict) -> str | None:
    previous = found.get(key)
    if previous is not None and previous != value:
        return _PIN_DISAGREE
    found[key] = value
    return None


_LEGACY_DATED = ("This realisation still references its foundation through a legacy pin. A dated read needs an explicit "
                 "migration first; neither the pinned nor the current meaning was substituted.")
_LEGACY_MIXED = ("This realisation mixes legacy pinned references with ordinary references. Migrate the pins explicitly; "
                 "no meaning was returned from either.")


def _references(loaded: Loaded, realisation_id: str) -> list[dict]:
    return [rel for rel in loaded.relationships if isinstance(rel, dict) and rel.get("type") == "references"
            and rel.get("from") == realisation_id]


def _public_time(time: dict | None) -> dict:
    time = time or {"mode": "current"}
    return {key: value for key, value in time.items() if key != "source_digests"}


def selected_source(loaded: Loaded, alias: str, time: dict, *, include_bytes: bool = False) -> dict:
    """Resolve a source identity and, on request, the bytes that match it."""
    declared = next((src for src in loaded.sources if isinstance(src, dict) and src.get("alias") == alias), None)
    if declared is None or not isinstance(declared.get("path"), str):
        return {"status": "undeclared", "sha256": None}
    path = declared["path"]
    expected = declared.get("sha256")
    historical = time.get("mode") == "as_of"
    if not isinstance(expected, str):
        expected = (time.get("source_digests") or {}).get(alias) if historical else None
    if historical and expected is None:
        return {"status": "unrecorded", "sha256": None}
    present = _file_digest(loaded.root, path, loaded.captures)
    if expected is None or expected == present:
        status = "verified" if expected else "current" if present else "unavailable"
        result = {"status": status, "sha256": expected or present}
        if include_bytes and present:
            source = loaded.captures.get(path)
            try:
                payload = source.encode("utf-8") if isinstance(source, str) else (loaded.root / path).read_bytes()
            except OSError:
                payload = None
            if payload is not None and hashlib.sha256(payload).hexdigest() == present:
                result["bytes"] = payload
        return result
    payload = _git_bytes(loaded.root, declared.get("ref") or "", path)
    if payload is not None and hashlib.sha256(payload).hexdigest() == expected:
        result = {"status": "verified-git", "sha256": expected}
        if include_bytes:
            result["bytes"] = payload
        return result
    return {"status": "changed" if present else "unavailable", "sha256": expected}


def context_identity(loaded, realisation_id, selection, selected, edges, sources) -> str:
    from scl.chronology import interpretation

    projection = semantic_projection(loaded)
    return hashlib.sha256(canonical({
        "realisation": realisation_id, "selection": selection,
        "records": {rid: project_record(node, projection) if projection else node for rid, node in selected.items()},
        "relationships": sorted((project_relationship(rel, projection) if projection else rel for rel in edges), key=canonical),
        "interpretation": interpretation(loaded.metamodel), "sources": sources,
    })).hexdigest()


def chronological_view(loaded: Loaded, realisation_id: str, selection: str, time: dict | None) -> dict:
    """One context from one model state: current, or reconstructed at a cutoff.

    Foundation meaning is the referenced foundations' records in that same
    state, and local meaning is the realisation's own records in it, so the
    two can never come from different times. Identity follows the selected
    records, their relationship graph, and the sources they cite.
    """
    time = time or {"mode": "current"}
    references = _references(loaded, realisation_id)
    foundations = sorted({rel.get("to") for rel in references if isinstance(rel.get("to"), str)})
    local_live = _live_local_ids(loaded, realisation_id)
    missing = [fid for fid in foundations if loaded.by_id.get(fid, {}).get("type") != "Foundation"]
    if missing:
        view = _incomplete_view(loaded, realisation_id, local_live, [], "context.foundation",
                                f"Referenced foundation {missing[0]} is not in the model at this time. No other meaning was substituted.",
                                "unresolved", selection)
        view.update(time=_public_time(time), foundations={})
        return view
    by_id = loaded.by_id
    records = {record_id: node for record_id, node in by_id.items()
               if isinstance(node, dict) and _node_foundation(node, record_id, by_id) in foundations}
    local = local_live - set(records)
    relationships = [rel for rel in loaded.relationships if isinstance(rel, dict)
                     and isinstance(rel.get("from"), str) and isinstance(rel.get("to"), str)]
    edges_by_source: dict[str, list[dict]] = {}
    for rel in relationships:
        edges_by_source.setdefault(rel["from"], []).append(rel)
    bodies = {**records, **{record_id: by_id[record_id] for record_id in local}}
    for record_id, node in by_id.items():
        if node.get("type") in {"Linkage", "Domain"}:
            bodies.setdefault(record_id, node)
    bodies[realisation_id] = by_id[realisation_id]
    ids = set(local) | set(foundations) | {realisation_id}
    if selection == "foundation":
        ids.update(records)
    for fid in foundations:
        bodies[fid] = by_id[fid]
    unavailable: set[str] = set()
    pending = list(ids)
    while True:
        while pending:
            current = pending.pop()
            body = bodies[current]
            metadata = body.get("metadata") if isinstance(body.get("metadata"), dict) else {}
            needs = _warrant_references(metadata.get("epistemic"))
            if body.get("type") == "Linkage":
                needs.extend(_linkage_endpoints(body) or [])
            needs.extend(rel["to"] for rel in edges_by_source.get(current, []) if rel.get("type") in {"depends_on", "owned_by"})
            for target in needs:
                if target in ids:
                    continue
                if target in bodies:
                    ids.add(target)
                    pending.append(target)
                else:
                    unavailable.add(target)
        # Joined linkages can have dependencies and can themselves be endpoints.
        for record_id, body in bodies.items():
            if record_id in ids or body.get("type") != "Linkage":
                continue
            endpoints = _linkage_endpoints(body) or []
            if endpoints and all(endpoint in ids for endpoint in endpoints):
                ids.add(record_id)
                pending.append(record_id)
        if not pending:
            break
    from scl.model import CONTRIBUTES, qualified
    edges = [rel for rel in relationships if rel["to"] in ids and
             (rel["from"] in ids or (rel.get("type") == CONTRIBUTES and qualified(rel["from"])))]
    selected = {record_id: bodies[record_id] for record_id in ids}
    source_identities = {}
    sources = {}
    for alias in sorted(_cited_aliases(selected)):
        source = selected_source(loaded, alias, time)
        sources[alias] = source["status"]
        declared = next((item for item in loaded.sources if isinstance(item, dict) and item.get("alias") == alias), {})
        source_identities[alias] = {"path": declared.get("path"), "sha256": source["sha256"]}
        if source["status"] not in {"verified", "verified-git", "current"}:
            unavailable.add(f"source:{alias}")
    projection = semantic_projection(loaded)
    meaning = {rid: project_record(node, projection) if projection else node for rid, node in selected.items()}
    digests = {fid: hashlib.sha256(canonical({
        rid: meaning[rid] for rid in ids if _node_foundation(bodies[rid], rid, by_id) == fid
    })).hexdigest() for fid in foundations}
    local_revision = _local_revision(loaded, local)
    public = _public_time(time)
    identity = context_identity(loaded, realisation_id, selection, selected, edges, source_identities)
    return {
        "realisation": realisation_id, "selection": selection, "status": "resolved", "rule": None, "message": "",
        "ids": ids, "local": local, "records": {rid: records[rid] for rid in ids & records.keys()},
        "bodies": selected, "endpoints": {}, "edges": edges, "owners": _owners_from_edges(edges),
        "revisions": [], "pins": {}, "foundations": digests, "local_revision": local_revision, "identity": identity,
        "unavailable": sorted(unavailable), "projections": {}, "sources": sources,
        "complete": not unavailable, "time": public,
    }


def context_view(loaded: Loaded, realisation_id: str, time: dict | None = None) -> dict | None:
    """The one resolved view of a realisation context, or a typed reason it is not resolved.

    Foundation meaning comes only from each verified pin. Local meaning comes
    from the realisation's current local baseline, so a local edit changes the
    local revision and the composed identity but not pinned foundation meaning.
    Historical foundation authority beats live authority for the same identity.
    Two foundations may sit at different verified revisions; the same record
    with two bodies is a conflict. A missing, corrupt, legacy or wrong-foundation
    pin does not fall back to live foundation records. A depends_on target the
    view cannot supply is listed as unavailable and the view is not complete.

    Every scoped read (find, get, trace, dependants, classification) uses
    `bodies`, `edges` and `owners` from this view and nothing else.
    """
    node = loaded.by_id.get(realisation_id)
    if not isinstance(node, dict) or node.get("type") != "Realisation":
        return None
    selection = _context_selection(node)
    local_live = _live_local_ids(loaded, realisation_id)
    pins = _foundation_pins(loaded, realisation_id)
    if selection not in {"closure", "foundation"}:
        view = _incomplete_view(
            loaded, realisation_id, set(), [], "realisation.context",
            "context_selection must be closure or foundation.", "invalid",
        )
        view.update(time=_public_time(time), foundations={})
        return view
    if not pins:
        return chronological_view(loaded, realisation_id, selection, time)
    mixed = len(_references(loaded, realisation_id)) != len(pins)
    if (time or {}).get("mode") == "as_of" and not mixed and all(
        current_foundation_revision(loaded, foundation_id) == revision for foundation_id, revision in pins
    ):
        # At this cutoff each pin named exactly the foundation meaning recorded
        # then, so the dated view is what the pin meant. Nothing is rebased.
        view = chronological_view(loaded, realisation_id, selection, time)
        view["pins"] = {foundation_id: revision for foundation_id, revision in pins}
        view["revisions"] = [revision for _foundation_id, revision in pins]
        return view
    # Otherwise legacy pins stay readable only for a current read, through the
    # earlier pin resolver, until they are migrated explicitly.
    if (time or {}).get("mode") == "as_of" or mixed:
        message = _LEGACY_DATED if (time or {}).get("mode") == "as_of" else _LEGACY_MIXED
        view = _incomplete_view(loaded, realisation_id, local_live, pins, "history.legacy", message, "unresolved", selection)
        view.update(time=_public_time(time), foundations={})
        return view
    view = _legacy_pin_view(loaded, realisation_id, selection, local_live, pins)
    view.update(time=_public_time(time), foundations={})
    return view


def _legacy_pin_view(loaded: Loaded, realisation_id: str, selection: str, local_live: set[str],
                     pins: list[tuple[str, str]]) -> dict:
    """The earlier pin resolver, kept as an explicit compatibility path."""

    def incomplete(rule: str, message: str, status: str) -> dict:
        return _incomplete_view(loaded, realisation_id, local_live, pins, rule, message, status, selection)

    records: dict[str, dict] = {}
    endpoints: dict[str, dict] = {}
    edges_by_id: dict[str, dict] = {}
    projections: dict[str, dict] = {}
    sources: dict[str, str] = {}
    unavailable: set[str] = set()
    for foundation_id, revision in pins:
        document, rule, message = resolve_revision(loaded.root, revision)
        if rule:
            return incomplete(rule, message or _LIVE_WITHHELD, "unresolved")
        if document is None:
            return incomplete("revision.unavailable", _LIVE_WITHHELD, "unresolved")
        if document.get("legacy"):
            return incomplete("revision.partial", _LEGACY_LIMIT, "partial")
        stored = document.get("records") if isinstance(document.get("records"), dict) else {}
        anchor = stored.get(foundation_id)
        if not isinstance(anchor, dict) or anchor.get("type") != "Foundation":
            return incomplete("revision.foundation", _WRONG_FOUNDATION, "unresolved")
        if document.get("format") == FOUNDATION_FORMAT:
            if document.get("foundation") != foundation_id:
                return incomplete("revision.foundation", _WRONG_FOUNDATION, "unresolved")
            sliced_records = dict(stored)
            sliced_edges = list(document["relationships"])
            sliced_endpoints = dict(document["endpoints"])
            projections[foundation_id] = {"format": FOUNDATION_FORMAT, **document["projection"]}
            for source in document["sources"]:
                if isinstance(source, dict):
                    status = source_status(loaded.root, source)
                    sources[f"{foundation_id}:{source.get('alias')}"] = status
                    if status not in {"verified", "verified-git"}:
                        unavailable.add(f"source:{source.get('alias')}")
        else:
            sliced_records, sliced_edges, sliced_endpoints = _foundation_slice(document, foundation_id)
            projections[foundation_id] = {"format": CONTRACT_FORMAT}
        for record_id, item in sliced_records.items():
            if _remember(records, record_id, item):
                return incomplete("revision.conflict", _PIN_DISAGREE, "conflict")
        for relationship in sliced_edges:
            identity = relationship.get("id")
            key = identity if isinstance(identity, str) and identity else canonical(relationship)
            if _remember(edges_by_id, key, relationship):
                return incomplete("revision.conflict", _PIN_DISAGREE, "conflict")
        for endpoint_id, info in sliced_endpoints.items():
            if _remember(endpoints, endpoint_id, info):
                return incomplete("revision.conflict", _PIN_DISAGREE, "conflict")
    # Historical foundation authority wins: a record that the pin holds as
    # foundation meaning is not local, even if live authority has moved it.
    local = local_live - set(records)
    for relationship in _local_edges(loaded, local):
        identity = relationship.get("id")
        key = identity if isinstance(identity, str) and identity else canonical(relationship)
        edges_by_id.setdefault(key, relationship)
    edges = list(edges_by_id.values())
    bodies: dict[str, dict] = dict(records)
    for record_id in local:
        bodies[record_id] = loaded.by_id[record_id]
    if selection == "foundation":
        ids = set(local) | set(records)
    else:
        ids = set(local)
        pending = list(local)
        while pending:
            current = pending.pop()
            for relationship in edges:
                if relationship.get("type") != "depends_on" or relationship.get("from") != current:
                    continue
                target = relationship.get("to")
                if not isinstance(target, str) or target in ids or target in unavailable:
                    continue
                if target in bodies:
                    ids.add(target)
                    pending.append(target)
                else:
                    unavailable.add(target)
    local_revision = _local_revision(loaded, local)
    return {
        "realisation": realisation_id,
        "selection": selection,
        "status": "resolved",
        "rule": None,
        "message": "",
        "ids": ids,
        "local": local,
        "records": records,
        "bodies": {record_id: bodies[record_id] for record_id in ids},
        "endpoints": endpoints,
        "edges": edges,
        "owners": _owners_from_edges(edges),
        "revisions": [revision for _foundation, revision in pins],
        "pins": {foundation: revision for foundation, revision in pins},
        "local_revision": local_revision,
        "identity": _view_identity(realisation_id, selection, pins, local_revision),
        "unavailable": sorted(unavailable),
        "projections": projections,
        "sources": dict(sorted(sources.items())),
        "complete": not unavailable,
    }


def view_metadata(view: dict) -> dict:
    """Context identity returned with every scoped response."""
    return {
        "realisation": view["realisation"],
        "status": view["status"],
        "complete": view["complete"],
        "rule": view["rule"],
        "message": view["message"],
        "selection": view["selection"],
        "time": view.get("time", {"mode": "current"}),
        "foundations": dict(sorted(view.get("foundations", {}).items())),
        "pins": dict(sorted(view["pins"].items())),
        "revisions": list(view["revisions"]),
        "local_revision": view["local_revision"],
        "identity": view["identity"],
        "unavailable": list(view["unavailable"]),
        "projections": dict(sorted(view.get("projections", {}).items())),
        "sources": dict(view.get("sources", {})),
    }


def _pin_conflict_findings(loaded: Loaded) -> list[Finding]:
    """Disagreeing bodies of one record, or a pin to another foundation's snapshot.

    Different foundation revisions are not a conflict.
    """
    findings = []
    pinned = {rel.get("from") for rel in loaded.relationships if isinstance(rel, dict)
              and rel.get("type") == "references" and isinstance(rel.get("from"), str) and "pin" in rel}
    for realisation_id in sorted(pinned):
        view = context_view(loaded, realisation_id)
        if view is None or (view["status"] != "conflict" and view["rule"] != "revision.foundation"):
            continue
        findings.append(Finding("realisation.pin", view["message"], realisation_id))
    return findings


def resolved_context(loaded: Loaded, realisation_id: str) -> set[str] | None:
    """Local records plus the shared meaning that realisation actually consumes.

    The default follows depends_on from that realisation into the referenced
    foundation. context_selection "foundation" includes the whole referenced
    foundation. A verified pin supplies historical edges and historical local
    membership. An unresolved or legacy pin does not add live foundation
    records. An invalid context_selection matches nothing.
    """
    view = context_view(loaded, realisation_id)
    if view is None:
        return None
    if view["status"] == "invalid":
        return set()
    if view["status"] != "resolved":
        return set(view["local"])
    return set(view["ids"])


def pinned_record_revision(loaded: Loaded, realisation_id: str, record_id: str, stored: dict | None = None) -> str | None:
    """Revision of the foundation slice that holds this historical record."""
    foundation_id = _record_foundation(stored, record_id) if isinstance(stored, dict) else None
    if foundation_id is None:
        return _pin_revision(loaded, realisation_id, record_id)
    for target, revision in _foundation_pins(loaded, realisation_id):
        if target == foundation_id:
            return revision
    return None


def consumed_foundations(loaded: Loaded) -> dict[str, set[str]]:
    """Foundations named by each realisation's references edges."""
    found: dict[str, set[str]] = {}
    by_id = loaded.by_id
    for relationship in loaded.relationships:
        if not isinstance(relationship, dict) or relationship.get("type") != "references":
            continue
        source = relationship.get("from")
        target = relationship.get("to")
        if not isinstance(source, str) or not isinstance(target, str):
            continue
        if by_id.get(source, {}).get("type") != "Realisation" or by_id.get(target, {}).get("type") != "Foundation":
            continue
        found.setdefault(source, set()).add(target)
    return found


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


def _dependant_closure(record_id: str, incoming: dict[str, list[str]]) -> tuple[list[str], bool]:
    """Records that depend on record_id, including through other dependants. Cycles stop."""
    affected: list[str] = []
    seen: set[str] = set()
    stack = {record_id}
    frames = [(record_id, iter(incoming.get(record_id, [])))]
    cyclic = False
    while frames:
        _current, children = frames[-1]
        try:
            source = next(children)
        except StopIteration:
            finished, _children = frames.pop()
            stack.discard(finished)
            continue
        if source in stack:
            cyclic = True
            continue
        if source in seen:
            continue
        seen.add(source)
        affected.append(source)
        stack.add(source)
        frames.append((source, iter(incoming.get(source, []))))
    return sorted(seen), cyclic


def _global_impact_error(loaded: Loaded) -> str | None:
    identities = [node.get("id") for node in loaded.nodes if isinstance(node, dict) and isinstance(node.get("id"), str) and node.get("id")]
    if len(identities) != len(set(identities)):
        return "The model has a duplicate record id. Domain impact is unknown."
    if any(not isinstance(node, dict) for node in loaded.nodes):
        return "The model has a record that is not an object. Domain impact is unknown."
    if any(not isinstance(relationship, dict) for relationship in loaded.relationships):
        return "The model has a relationship that is not an object. Domain impact is unknown."
    return None


def _domains_of(idents: set[str] | list[str], owners: dict[str, list[str]], domain_ids: set[str]) -> set[str]:
    found: set[str] = set()
    for ident in idents:
        if ident in domain_ids:
            found.add(ident)
        for domain in owners.get(ident, []):
            if domain in domain_ids:
                found.add(domain)
    return found


def analyse_impact(loaded: Loaded, record_id: str, change_kind: str, time: dict | None = None) -> dict:
    """Impact from the changed record and explicit dependencies.

    `internal` does not erase dependants. A domain that owns an affected record
    is not reported as unaffected. A compatible pin with no stored contract stays
    unknown. A stored contract that differs is affected, and one that matches is
    neither. `pins_rewritten` stays false.
    """
    if record_id not in loaded.by_id:
        raise ServiceError("record.missing", "No record with that id; use find_records.", record_id)
    if change_kind not in {"internal", "contract", "revision"}:
        raise ServiceError("impact.kind", "change_kind must be internal, contract or revision.", record_id)
    owners = _owners(loaded)
    domain_ids = {node["id"] for node in loaded.nodes if isinstance(node, dict) and node.get("type") == "Domain" and isinstance(node.get("id"), str)}
    domains = sorted(domain_ids)
    incoming: dict[str, list[str]] = {}
    invalid_edges: list[tuple[str, str, str]] = []
    uncertainty: list[str] = []
    for relationship in loaded.relationships:
        if not isinstance(relationship, dict) or relationship.get("type") != "depends_on":
            continue
        source = relationship.get("from")
        target = relationship.get("to")
        rel_id = relationship.get("id") if isinstance(relationship.get("id"), str) else ""
        source_ok = isinstance(source, str) and source in loaded.by_id
        target_ok = isinstance(target, str) and target in loaded.by_id
        if source_ok and target_ok:
            incoming.setdefault(target, []).append(source)
            continue
        invalid_edges.append((source if isinstance(source, str) else "", target if isinstance(target, str) else "", rel_id))
    # Semantic dependencies beyond depends_on: a claim whose warrant cites
    # this record as grounds or target, and a linkage that has it as an
    # endpoint. Attribution is provenance, not a dependency of content.
    for source, target in semantic_references(loaded):
        if target in loaded.by_id and source in loaded.by_id:
            incoming.setdefault(target, []).append(source)
    affected, cyclic = _dependant_closure(record_id, incoming)
    affected_set = set(affected)
    if cyclic:
        uncertainty.append("A depends_on cycle includes this record. Affected ids are the records reached before the cycle repeated.")
    invalid: list[str] = []
    invalid_records: set[str] = set()
    for source, target, rel_id in invalid_edges:
        ends = [item for item in (source, target) if item]
        if record_id not in ends and not any(item in affected_set for item in ends):
            continue
        if rel_id:
            invalid.append(rel_id)
        for item in ends:
            if item not in loaded.by_id:
                invalid.append(item)
            elif item != record_id and item not in affected_set:
                invalid.append(item)
                invalid_records.add(item)
        uncertainty.append("A depends_on edge does not connect two records. Unresolved ids are invalid, not unaffected.")
    unknown: set[str] = set()
    if change_kind == "revision":
        affected_set.update(pinned_realisations(loaded, record_id, "exact"))
        missing_pins = []
        for realisation_id in pinned_realisations(loaded, record_id, "compatible"):
            stored_document, problem = _pinned_view(loaded, realisation_id, record_id)
            if problem:
                invalid.append(realisation_id)
                uncertainty.append(f"Compatible pin {realisation_id} failed revision verification ({problem}). It is invalid, not unaffected.")
            elif stored_document is None:
                missing_pins.append(realisation_id)
            else:
                matched = _views_match(stored_document, loaded, record_id)
                if matched is False:
                    affected_set.add(realisation_id)
                elif matched is None:
                    unknown.add(realisation_id)
                    uncertainty.append(
                        "Compatible pin "
                        + realisation_id
                        + " matches a legacy contract projection only in the fields it stored. "
                        "Relationships and later fields were not in that snapshot."
                    )
        unknown.update(missing_pins)
        if missing_pins:
            uncertainty.append(
                "Compatible pins are unknown until compatibility evidence exists: " + ", ".join(missing_pins)
            )
        for relationship in loaded.relationships:
            if not isinstance(relationship, dict) or relationship.get("type") != "references":
                continue
            if relationship.get("to") not in _foundation_ids(loaded, record_id):
                continue
            if "pin" not in relationship:
                # An ordinary reference follows current meaning. Its realisation
                # is affected when its view at this time includes the record.
                source = relationship.get("from")
                view = context_view(loaded, source, time) if isinstance(source, str) else None
                if view is None:
                    continue
                if view["status"] == "resolved" and record_id in view["ids"]:
                    affected_set.add(source)
                elif view["status"] != "resolved" or not view["complete"]:
                    unknown.add(source)
                    uncertainty.append(f"Realisation {source} has no complete context at this time, so its exposure is unknown.")
                continue
            pin = relationship.get("pin") if isinstance(relationship.get("pin"), dict) else {}
            if pin.get("compatibility") in PIN_COMPATIBILITY:
                continue
            source = relationship.get("from")
            rel_id = relationship.get("id") if isinstance(relationship.get("id"), str) else ""
            invalid.append(rel_id or (source if isinstance(source, str) else "references"))
            uncertainty.append("A references pin has no exact or compatible marker. It is invalid, not unaffected.")
    unknown -= affected_set
    affected_domains = _domains_of({record_id}, owners, domain_ids) | _domains_of(affected_set, owners, domain_ids)
    invalid_domains = _domains_of(invalid_records, owners, domain_ids)
    unknown_domains = _domains_of(unknown, owners, domain_ids)
    global_error = _global_impact_error(loaded)
    if global_error:
        uncertainty.append(global_error)
        unknown_domains = domain_ids - affected_domains - invalid_domains
        unaffected: list[str] = []
    else:
        blocked = affected_domains | invalid_domains | unknown_domains
        unaffected = [domain for domain in domains if domain not in blocked]
    return {
        "record_id": record_id,
        "change_kind": change_kind,
        "affected": sorted(affected_set),
        "invalid": sorted(set(invalid)),
        "unknown": sorted(unknown),
        "affected_domains": sorted(affected_domains),
        "unaffected_domains": unaffected,
        "unknown_domains": sorted(unknown_domains),
        "pins_rewritten": False,
        "uncertainty": sorted(set(uncertainty)),
    }


def scope_report(loaded: Loaded, time: dict | None = None) -> dict:
    from scl.questions import question_findings

    structural, unchecked = historical_structural_findings(loaded, time or {"mode": "current"})
    model = list(structural)
    if (time or {}).get("mode") != "as_of":
        model += question_findings(loaded.root, "project", loaded.model_location)
    by_id = loaded.by_id
    owners = _owners(loaded)
    domains = {node["id"]: [] for node in loaded.nodes if isinstance(node, dict) and node.get("type") == "Domain"}
    linkages = {node["id"]: [] for node in loaded.nodes if isinstance(node, dict) and node.get("type") == "Linkage"}
    relationships: dict[str, dict] = {}
    for relationship in loaded.relationships:
        if isinstance(relationship, dict) and isinstance(relationship.get("id"), str):
            relationships.setdefault(relationship["id"], relationship)
    global_findings: list[Finding] = []
    placed_marker: set[tuple] = set()

    def place(bucket: dict, key: str, finding: Finding) -> None:
        marker = (id(bucket), key, finding.rule, finding.record_id, finding.message)
        if marker in placed_marker:
            return
        placed_marker.add(marker)
        bucket[key].append(finding)

    for finding in structural:
        if not finding.record_id:
            global_findings.append(finding)
            continue
        node = by_id.get(finding.record_id)
        if finding.rule.startswith("linkage.") or (node and node.get("type") == "Linkage"):
            if finding.record_id in linkages:
                place(linkages, finding.record_id, finding)
            else:
                global_findings.append(finding)
            continue
        placed = False
        for domain in owners.get(finding.record_id, []):
            if domain in domains:
                place(domains, domain, finding)
                placed = True
        if placed:
            continue
        relationship = relationships.get(finding.record_id)
        if relationship is None:
            continue
        for end in ("from", "to"):
            ident = relationship.get(end)
            if not isinstance(ident, str):
                continue
            if ident in linkages:
                place(linkages, ident, finding)
                placed = True
            for domain in owners.get(ident, []):
                if domain in domains:
                    place(domains, domain, finding)
                    placed = True
        if not placed:
            global_findings.append(finding)
    scoped_sources = {}
    if unchecked:
        for owner, grouping in (("domain", domains), ("linkage", linkages)):
            for ident in grouping:
                selected = {key: node for key, node in by_id.items() if key == ident or
                            (owner == "domain" and ident in owners.get(key, []))}
                aliases = _cited_aliases(selected)
                scoped_sources[f"{owner}:{ident}"] = {key: reason for key, reason in unchecked.items() if key in aliases}
    return {"domains": domains, "linkages": linkages, "model": model, "global": global_findings,
            "not_checked_sources": unchecked, "scoped_sources": scoped_sources}


def migration_plan(loaded: Loaded, target: str) -> dict:
    current = active_version(loaded)
    new_types = {"Proposition", "Foundation", "Realisation", "Domain", "Linkage"}
    blocking = sorted(
        node["id"] for node in loaded.nodes if isinstance(node, dict) and node.get("type") in new_types
    )
    if target not in {"2.0.0", "2.1.0"}:
        raise ServiceError("metamodel.identity", "Migration target must be 2.0.0 or 2.1.0.")
    rollback_blocked = target == "2.0.0" and bool(blocking) or (target == "2.1.0" and False)
    steps = [
        "This operation does not write. metamodel.json and imk.json are inside the signed snapshot.",
        "Propose migration_change on its own with propose_change, then preview, approve and commit it like any "
        "change. It installs the shipped metamodel and sets the version (and model_id) in imk.json together, "
        "with a receipt and journal entry that trusted replay verifies. Do not edit either file by hand.",
        "Record arrays are not rewritten. 2.0.0 records stay valid at 2.1.0.",
        "Rebase any open proposal with update_proposal after the migration commits, and review it again.",
    ]
    migration_change = {"op": "migrate_metamodel", "target": target}
    if loaded.model_identity is not None:
        migration_change["model_id"] = loaded.model_identity
    elif target == "2.1.0":
        steps.append("Add model_id to migration_change: a stable, unique identity for this model. It cannot change later.")
    steps.append(
        "metadata.statement equal to description is redundant: alias_migration.changes removes it in an ordinary "
        "proposal. A divergent statement is listed under review and is never chosen automatically."
    )
    if target == "2.1.0" and current == "2.1.0" and semantic_projection(loaded) is None:
        steps.append("metamodel.json has no semantic_projection, so it differs from the shipped 2.1.0 metamodel and "
                     "migrate_metamodel will not replace it. Review projection_patch for an add-only amendment "
                     "and any compatibility findings.")
    if target == "2.0.0" and blocking:
        steps.append("Remove or retire 2.1.0-only records before returning the project to 2.0.0: " + ", ".join(blocking))
    if current == "2.1.0" and target == "2.0.0":
        steps.append("After 2.1.0 writes, a record's current provenance holds only its latest event; earlier events are "
                     "in the chronology journal. get_history still returns them after returning to 2.0.0, but tooling "
                     "that reads only inline provenance will not.")
    return {
        "dry_run": True,
        "writes": False,
        "from_version": current,
        "target": target,
        "record_rewrite": False,
        "blocking_records": blocking if target == "2.0.0" else [],
        "rollback_blocked": bool(blocking) if current == "2.1.0" and target == "2.0.0" else rollback_blocked,
        "steps": steps,
        "migration_change": migration_change,
        "alias_migration": alias_migration(loaded),
        "epistemic_migration": epistemic_migration(loaded),
        "linkage_migration": linkage_migration(loaded),
        "rollback": [
            "Propose migrate_metamodel back to the earlier version; never restore the files by hand.",
            "Rollback is safe when blocking_records is empty.",
            "Do not delete historical records. Retirement still needs a same-type successor.",
        ],
    }


def _normalise_relative(root: Path, raw: str) -> str | None:
    resolved = contained_path(root, raw)
    if resolved is None:
        return None
    try:
        return resolved.relative_to(root.resolve()).as_posix()
    except ValueError:
        return None


def _path_uses_alias(root: Path, relative: str) -> bool:
    """True when a path uses `..` or a symlink. Those can name a protected file."""
    current = root.resolve()
    for part in Path(relative).parts:
        if part in ("", "."):
            continue
        if part == "..":
            return True
        current = current / part
        if current.is_symlink():
            return True
        if not current.exists():
            return False
    return False


def _consumer_classification_path(relative: str) -> bool:
    if relative == "classification.json":
        return True
    parts = relative.split("/")
    if len(parts) < 2 or parts[0] != "classification":
        return False
    if any(part in ("", ".", "..") or part.startswith(".") for part in parts):
        return False
    name = parts[-1]
    return name.endswith(".json") and name != ".json"


def _protected_classification_target(relative: str, config: dict, model_location: str) -> str | None:
    from scl.export import DEFAULT_LAYOUT, generated_layout, generated_paths

    model = model_location.strip("/")
    # Both the configured and the default locations stay protected (#79).
    generated = {"docs/IOMR-developer-narrative.md"} | generated_paths(DEFAULT_LAYOUT)
    try:
        generated |= generated_paths(generated_layout(config))
    except ServiceError:
        pass
    if relative in {"imk.json", "meta/open-questions.md", "meta/required-skills.md", "validate-framework.py", "imk"} or relative in generated:
        return "configuration or generated output"
    if relative.startswith("docs/REQUIREMENTS-") or relative.startswith("docs/IOMR-"):
        return "generated documents"
    if model and (relative == model or relative.startswith(model + "/")):
        return "canonical model"
    if relative in {".git", ".scl", "src"} or relative.startswith((".git/", ".scl/", "src/", "releases/", "release-candidates/")):
        return "git metadata, service state or trusted code"
    for source in config.get("sources") or []:
        if isinstance(source, dict) and source.get("path") == relative:
            return "declared evidence"
    return None


def classification_relative(root: Path, config: dict, model_location: str) -> str:
    """Consumer classification lives at classification.json or under classification/.

    The allow-list is the constraint. Normalised aliases, symlinks and protected
    targets are rejected as well, so a path cannot stand in for evidence, the
    model, generated documents, configuration, service state, git metadata or
    trusted code.
    """
    raw = config.get("classification", "classification.json")
    if not isinstance(raw, str) or not raw.strip() or "\x00" in raw or "\\" in raw or raw.startswith("/"):
        raise ServiceError("storage.path", "Classification path must be a repository-relative file.")
    if _path_uses_alias(root, raw):
        raise ServiceError("storage.path", "Classification path must not use a symlink or a '..' alias.", raw)
    relative = _normalise_relative(root, raw)
    if relative is None:
        raise ServiceError("storage.path", "Classification path must stay inside the project.", raw)
    if _path_uses_alias(root, relative):
        raise ServiceError("storage.path", "Classification path must not use a symlink or a '..' alias.", relative)
    if not _consumer_classification_path(relative):
        raise ServiceError(
            "storage.path",
            "Classification must be classification.json or a JSON file under classification/.",
            relative,
        )
    protected = _protected_classification_target(relative, config, model_location)
    if protected:
        raise ServiceError("storage.path", f"Classification must not replace {protected}.", relative)
    return relative


def classification_digest(payload: bytes | None) -> str:
    return hashlib.sha256(payload if payload is not None else b"").hexdigest()


def _integer(value) -> bool:
    return type(value) is int


def _cached_view(loaded: Loaded, realisation_id: str, views: dict) -> dict | None:
    """Memoised views at one time. The key None holds that time, if any."""
    if realisation_id not in views:
        views[realisation_id] = context_view(loaded, realisation_id, views.get(None))
    return views[realisation_id]


def _matches_in(group: dict, body: dict | None, owners: list[str]) -> bool:
    """entity_types and domains, evaluated together on one representation."""
    if not isinstance(body, dict):
        return False
    if "entity_types" in group and body.get("type") not in group["entity_types"]:
        return False
    if "domains" in group and not any(domain in group["domains"] for domain in owners):
        return False
    return True


def _scope_applies(
    group: dict,
    record_id: str,
    owners: dict[str, list[str]],
    loaded: Loaded,
    views: dict,
) -> tuple[bool, str | None]:
    """AND across present dimensions, OR inside one dimension. Omitted means unrestricted.

    Without a realisations dimension the record is judged on the live model.
    With one, every dimension is judged together inside each named resolved
    view (its membership, its record body, its domain ownership) and the
    results are unioned. A view that matches certifies the assignment. A view
    that is not resolved never certifies it; if no resolved view matched and
    one named view is unresolved, the answer is unknown, not "outside".
    """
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
    if "realisations" not in group:
        return _matches_in(group, loaded.by_id.get(record_id), owners.get(record_id, [])), None
    unresolved = False
    for realisation_id in group["realisations"]:
        view = _cached_view(loaded, realisation_id, views)
        if view is None:
            continue
        if view["status"] == "invalid":
            continue
        if view["status"] != "resolved" or not view["complete"]:
            # Local membership, body and ownership come from the realisation's
            # own records at this time. An unresolved or incomplete view
            # certifies nothing else; anything else in it is unknown.
            if record_id in view["local"] and _matches_in(
                group, view["bodies"].get(record_id), view["owners"].get(record_id, []),
            ):
                return True, None
            unresolved = True
            continue
        if record_id not in view["ids"]:
            continue
        if _matches_in(group, view["bodies"].get(record_id), view["owners"].get(record_id, [])):
            return True, None
    if unresolved:
        return False, CONTEXT_UNRESOLVED
    return False, None


def _group_view_ids(group: dict, loaded: Loaded, views: dict) -> set[str]:
    """Record ids held by the resolved views a group names, including historical-only records."""
    found: set[str] = set()
    values = group.get("realisations")
    if not isinstance(values, list):
        return found
    for realisation_id in values:
        if not isinstance(realisation_id, str):
            continue
        view = _cached_view(loaded, realisation_id, views)
        if view is not None and view["status"] == "resolved" and view["complete"]:
            found |= view["ids"]
    return found


def _scope_blocked(group: dict) -> bool:
    for key in SCOPE_KEYS:
        if key not in group:
            continue
        values = group.get(key)
        if values is None or not isinstance(values, list) or any(not isinstance(item, str) or not item.strip() for item in values):
            return True
    return False


def classification_findings(document: dict, loaded: Loaded, time: dict | None = None) -> list[Finding]:
    try:
        return _classification_findings(document, loaded, time)
    except (TypeError, ValueError, RecursionError):
        return [Finding("classification.shape", "Classification contains a value that cannot be validated.")]


def _classification_findings(document: dict, loaded: Loaded, time: dict | None = None) -> list[Finding]:
    if not isinstance(document, dict) or set(document) - DOCUMENT_KEYS:
        return [Finding("classification.shape", "Classification needs groups and assignments, and no other keys.")]
    groups = document.get("groups")
    assignments = document.get("assignments")
    if not isinstance(groups, list) or not isinstance(assignments, list):
        return [Finding("classification.shape", "groups and assignments must be lists.")]
    findings: list[Finding] = []
    seen_groups: dict[str, dict] = {}
    allowed_types = {"Intent", "Outcome", "Model", "Requirement", "Actor", "System", "Policy", "Decision", "Project", "Proposition", "Foundation", "Realisation", "Domain", "Linkage"}
    known_domains = {node["id"] for node in loaded.nodes if isinstance(node, dict) and node.get("type") == "Domain"}
    known_realisations = {node["id"] for node in loaded.nodes if isinstance(node, dict) and node.get("type") == "Realisation"}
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
        elif isinstance(labels, list) and all(isinstance(item, str) for item in labels) and group["min"] > len({item for item in labels if item.strip()}):
            findings.append(Finding("classification.cardinality", "min exceeds the number of distinct labels.", group_id))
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
    views: dict = {None: time}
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
        if not isinstance(record_id, str) or (
            record_id not in loaded.by_id and record_id not in _group_view_ids(group, loaded, views)
        ):
            findings.append(Finding("classification.reference", "Assignment record does not exist.", str(record_id)))
            continue
        key = (group_id, record_id)
        if key in seen_assignments:
            findings.append(Finding("classification.assignment", "Duplicate assignment for this group and record.", record_id))
        seen_assignments.add(key)
        if not isinstance(labels, list) or not all(isinstance(item, str) for item in labels) or len(set(labels)) != len(labels):
            findings.append(Finding("classification.vocabulary", "Assignment labels must be unique strings.", record_id))
            continue
        vocabulary = group.get("labels")
        if isinstance(vocabulary, list) and all(isinstance(item, str) for item in vocabulary):
            unknown = sorted(set(labels) - set(vocabulary))
        else:
            unknown = []
        if unknown:
            findings.append(Finding("classification.vocabulary", "Unknown labels: " + ", ".join(unknown), record_id))
        if _integer(group.get("min")) and _integer(group.get("max")) and not group["min"] <= len(labels) <= group["max"]:
            findings.append(Finding("classification.cardinality", "Label count is outside min and max.", record_id))
        applies, problem = _scope_applies(group, record_id, owners, loaded, views)
        if problem:
            rule = "classification.context" if problem == CONTEXT_UNRESOLVED else "classification.scope"
            findings.append(Finding(rule, problem, record_id if rule == "classification.context" else group_id))
        elif not applies:
            findings.append(Finding("classification.scope", "Assignment is outside the group scope. An explicit empty scope matches nothing.", record_id))
    for group_id, group in seen_groups.items():
        if not _integer(group.get("min")) or group["min"] <= 0 or _scope_blocked(group):
            continue
        candidates = {node["id"] for node in loaded.nodes if isinstance(node, dict) and isinstance(node.get("id"), str) and node["id"]}
        candidates |= _group_view_ids(group, loaded, views)
        for candidate_id in sorted(candidates):
            applies, problem = _scope_applies(group, candidate_id, owners, loaded, views)
            if problem or not applies:
                continue
            if (group_id, candidate_id) not in seen_assignments:
                findings.append(Finding(
                    "classification.cardinality",
                    f"Required assignment for {group_id} is missing.",
                    candidate_id,
                ))
    return sorted(findings, key=lambda item: (item.rule, item.record_id, item.message))
