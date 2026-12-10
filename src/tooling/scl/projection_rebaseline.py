"""Read-only, revision-bound material for a separate pin-identity review."""

from __future__ import annotations

from scl.contracts import ServiceError
from scl.domain import digest
from scl.foundations import PROJECTION_KEY, context_view, resolve_revision
from scl.metamodel_patch import _projection_patch


def _serialisable(value):
    if isinstance(value, set):
        return sorted(value)
    if isinstance(value, list):
        return [_serialisable(item) for item in value]
    if isinstance(value, dict):
        return {key: _serialisable(item) for key, item in value.items()}
    return value


def _comparison(before, after):
    if before is None or after is None:
        return {"status": "unresolved"}
    changed = sorted(key for key in before.keys() | after.keys() if before.get(key) != after.get(key))
    dimensions = {
        key: {"before": digest(_serialisable(before.get(key))), "after": digest(_serialisable(after.get(key)))}
        for key in sorted(before.keys() | after.keys()) if key not in {"identity", "local_revision"}
    }
    comparable = before["complete"] and after["complete"]
    return {
        "status": "identity-only" if comparable and set(changed) <= {"identity", "local_revision"}
        else "context-changed" if comparable else "incomplete-context",
        "complete_before": before["complete"],
        "complete_after": after["complete"],
        "unavailable_before": before["unavailable"],
        "unavailable_after": after["unavailable"],
        "different_fields": changed,
        "before_identity": before["identity"],
        "after_identity": after["identity"],
        "before_local_revision": before["local_revision"],
        "after_local_revision": after["local_revision"],
        "dimensions": dimensions,
    }


def review_packet(loaded, revision):
    """Return inspection material for all pin references. No write operation is produced."""
    candidate, patch = _projection_patch(loaded)
    links = sorted(
        (link for link in loaded.relationships if link.get("type") == "references" and isinstance(link.get("pin"), dict)),
        key=lambda link: link["id"],
    )
    scopes = {link["from"] for link in links}
    comparison = {
        scope: _comparison(context_view(loaded, scope), context_view(candidate, scope))
        for scope in sorted(scopes)
    }
    references = []
    for link in links:
        pin = link["pin"]
        history, rule, _ = resolve_revision(loaded.root, pin["revision"])
        references.append({
            "reference": link["id"], "realisation": link["from"], "foundation": link["to"],
            "recorded_pin": pin,
            "archive_digest": digest(history) if history is not None and rule is None else None,
            "resolution_rule": rule,
            "compatibility_review_required": pin.get("compatibility") == "compatible",
        })
    rules = candidate.metamodel[PROJECTION_KEY]
    packet = {
        "contract": "scl.projection-rebaseline-review/1",
        "model_id": loaded.model_identity,
        "model_revision": revision,
        "metamodel_base_sha256": patch["base_sha256"],
        "metamodel_candidate_sha256": patch["candidate_sha256"],
        "foundations": patch["foundations"],
        "field_classification": {
            category: {"meaning": rule["semantic"], "operational": rule["operational"]}
            for category, rule in rules.items() if isinstance(rule, dict) and "semantic" in rule
        },
        "references": references,
        "contexts": comparison,
        "authorised": False,
        "writes": False,
    }
    return {**packet, "packet_sha256": digest(packet)}


def verify_packet(loaded, revision, packet):
    """Check exact review evidence against a fresh service read; confer no authority."""
    if packet != review_packet(loaded, revision):
        raise ServiceError("metamodel.rebaseline_drift", "The review packet differs from the current exact inputs.")
    return {"matches": True, "authorised": False, "writes": False}
