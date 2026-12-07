"""Explicit migration of legacy pinned references (#62, step 3).

A pin named a content-addressed foundation revision and carried no time. The
chronology-first model has no pin: a consumer follows current meaning, or
asks for a recorded date. Moving a pinned consumer is therefore a decision,
not a conversion. This module only plans it. It reports, for each pinned
reference, what the archived snapshot holds, whether that meaning still
equals the current foundation, and when (if ever) the recorded journal shows
the foundation with that meaning. It proposes the changes, and an ordinary
reviewed proposal applies them. Archived revision files are never touched.
Nothing here invents a date: a pin the journal cannot place is undated.
"""
from __future__ import annotations

from copy import deepcopy
import hashlib

from scl.chronology import apply_delta, gaps, loaded_at, semantic_state, state_digest, verify
from scl.domain import canonical
from scl.foundations import (
    CONTRACT_FORMAT,
    FOUNDATION_FORMAT,
    _foundation_slice,
    current_foundation_revision,
    foundation_contract,
    resolve_revision,
    semantic_projection,
)


def _archive(loaded, foundation_id: str, revision: str) -> dict:
    document, rule, _message = resolve_revision(loaded.root, revision)
    if rule:
        return {"status": "invalid", "rule": rule, "records": None}
    if document is None:
        return {"status": "unavailable", "rule": "revision.unavailable", "records": None}
    if document.get("legacy"):
        records, _edges, _ends = _foundation_slice(document, foundation_id)
        return {"status": "partial", "format": "legacy", "records": records, "relationships": None}
    if document.get("format") == FOUNDATION_FORMAT:
        if document.get("foundation") != foundation_id:
            return {"status": "invalid", "rule": "revision.foundation", "records": None}
        return {"status": "resolved", "format": FOUNDATION_FORMAT, "records": document["records"],
                "relationships": document["relationships"]}
    records, edges, _ends = _foundation_slice(document, foundation_id)
    return {"status": "resolved", "format": CONTRACT_FORMAT, "records": records, "relationships": edges}


def _compare(archive: dict, contract: dict | None) -> tuple[str, list[str]]:
    """unchanged, diverged (with record ids) or unknown."""
    if archive["records"] is None or contract is None:
        return "unknown", []
    old, new = archive["records"], contract["records"]
    differing = sorted(key for key in set(old) | set(new) if old.get(key) != new.get(key))
    if archive.get("format") != FOUNDATION_FORMAT:
        # Earlier envelopes stored another projection; a difference may be shape, not meaning.
        return ("unknown", differing) if differing or archive["relationships"] is None else ("unchanged", [])
    if differing:
        return "diverged", differing
    edges = lambda items: sorted(canonical(item) for item in items)
    if edges(archive["relationships"]) != edges(contract["relationships"]):
        return "diverged", []
    return "unchanged", []


def _recorded_intervals(loaded, entries: list[dict], wanted: dict[str, set[str]]) -> dict:
    """For each (foundation, revision), the transactions whose resulting state had that meaning.

    Walks the verified journal back from the current state once, undoing one
    transaction at a time, and computes each wanted foundation's revision at
    every step. Returns {} entries for pairs never seen. Unavailable when the
    journal does not verify, the model drifted, or a gap interrupts the walk.
    """
    if not entries:
        return {"status": "unrecorded", "found": {}}
    if verify(entries) or state_digest(semantic_state(loaded)) != entries[-1]["state_digest"]:
        return {"status": "unverified", "found": {}}
    stop = max(gaps(entries), default=0)
    projection = semantic_projection(loaded)
    found: dict[tuple[str, str], list[int]] = {}
    state = deepcopy(semantic_state(loaded))
    for entry in reversed(entries):
        if entry["seq"] <= stop:
            break
        view = loaded_at(loaded, state)
        for foundation_id, revisions in wanted.items():
            if projection is None:
                break
            digest = hashlib.sha256(canonical(foundation_contract(view, foundation_id, projection))).hexdigest()
            if digest in revisions:
                found.setdefault((foundation_id, digest), []).append(entry["seq"])
        for change in entry["changes"]:
            bucket = state[change["kind"]]
            if change["undo"] is None:
                bucket.pop(change["id"], None)
            else:
                bucket[change["id"]] = apply_delta(bucket.get(change["id"]), change["undo"])
    return {"status": "recorded" if not stop else "partial", "found": found, "from_transaction": stop + 1}


def pin_migration_plan(loaded, entries: list[dict], realisation: str | None = None) -> dict:
    projection = semantic_projection(loaded)
    pinned = []
    for relationship in loaded.relationships:
        if not isinstance(relationship, dict) or relationship.get("type") != "references" or "pin" not in relationship:
            continue
        if realisation is not None and relationship.get("from") != realisation:
            continue
        pin = relationship.get("pin") if isinstance(relationship.get("pin"), dict) else {}
        pinned.append((relationship, pin))
    wanted: dict[str, set[str]] = {}
    for relationship, pin in pinned:
        if isinstance(relationship.get("to"), str) and isinstance(pin.get("revision"), str):
            wanted.setdefault(relationship["to"], set()).add(pin["revision"])
    history = _recorded_intervals(loaded, entries, wanted)
    by_seq = {entry["seq"]: entry for entry in entries}
    items = []
    for relationship, pin in sorted(pinned, key=lambda pair: str(pair[0].get("id"))):
        realisation_id, foundation_id = relationship.get("from"), relationship.get("to")
        revision = pin.get("revision")
        archive = _archive(loaded, foundation_id, revision) if isinstance(revision, str) else {"status": "invalid", "rule": "realisation.pin", "records": None}
        contract = foundation_contract(loaded, foundation_id, projection) if projection else None
        meaning, differing = _compare(archive, contract)
        seqs = history["found"].get((foundation_id, revision), [])
        if seqs:
            first, last = min(seqs), max(seqs)
            until = by_seq[last + 1]["recorded_at"] if last + 1 in by_seq else None
            recorded = {"first_transaction": first, "from": by_seq[first]["recorded_at"],
                        "last_transaction": last, "until": until, "still_current": until is None}
        else:
            recorded = None
        undated = {"unrecorded": "This project has no recorded chronology.",
                   "unverified": "The journal does not verify against the current model.",
                   "partial": f"The journal is reliable only from transaction {history.get('from_transaction')}.",
                   "recorded": "No recorded transaction had this foundation meaning."}[history["status"]]
        facts = [f"Migrated from legacy pin {revision} ({pin.get('compatibility')})."]
        if meaning == "unchanged":
            facts.append("The pinned meaning equals the current foundation, so nothing changes for this consumer.")
        elif meaning == "diverged":
            facts.append("The current foundation differs from the pinned meaning" +
                         (f" in {', '.join(differing)}." if differing else " in its relationships.") +
                         " The consumer now follows current meaning by decision.")
        else:
            facts.append("Whether the current foundation equals the pinned meaning is unknown; the archive stays readable by revision.")
        facts.append(f"Recorded as current from {recorded['from']}." if recorded else "The pin has no recorded date.")
        items.append({
            "relationship": relationship.get("id"),
            "realisation": realisation_id,
            "foundation": foundation_id,
            "pin": pin,
            "archive": {key: value for key, value in archive.items() if key not in {"records", "relationships"}},
            "current_revision": current_foundation_revision(loaded, foundation_id) if isinstance(foundation_id, str) else None,
            "meaning": meaning,
            "differing_records": differing,
            "recorded": recorded,
            "undated_reason": None if recorded else undated,
            "changes": [
                {"op": "remove_relationship", "id": relationship.get("id"),
                 "reason": "Replace the legacy pin with an ordinary reference; the archived revision stays readable."},
                {"op": "add_relationship", "relationship": {
                    "type": "references", "from": realisation_id, "to": foundation_id, "rationale": " ".join(facts)}},
            ],
        })
    return {
        "dry_run": True,
        "writes": False,
        "history": history["status"],
        "references": items,
        "note": ("Each reference is migrated only by an ordinary reviewed proposal using its changes. "
                 "A consumer that must keep the pinned meaning reads the archived revision explicitly, "
                 "or reads by its recorded date when one exists. Archived revision files are not changed."),
    }
