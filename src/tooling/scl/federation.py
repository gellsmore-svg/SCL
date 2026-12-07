"""Federated intent resolution (#65, Slice 2).

A model has a stable logical identity (`model_id` in imk.json), independent of
where it is stored. A record in another model is addressed as
`model::record`. A consumer-local catalogue (`federation.json`) maps model
identities to read-only providers; the first and only provider kind is a
local folder. The catalogue is location, not meaning: moving a provider is a
catalogue edit and changes no relationship.

The consumer owns each cross-model relationship, `contributes_to`, from an
external Intent to one of its own Intents. Suppliers are never written,
referenced back or copied. Everything here only reads, and a provider is read
without taking its lock or running its recovery, so not even a lock file is
created in a supplier.

Each model is read at the requested time through its own chronology. The
result reports each source's actual resolved time; there is no global
distributed snapshot. Missing, denied, mismatched or historically
unavailable sources are explicit and never replaced by current or cached
content.
"""
from __future__ import annotations

import json
from pathlib import Path

from scl.contracts import ServiceError
from scl.model import CONTRIBUTES, MODEL_ID, qualified

CATALOGUE = "federation.json"
PROVIDER_KINDS = {"local-folder"}
NOTE = ("Each model is read at the requested time through its own recorded history; times are per source, "
        "not one global snapshot. A contribution states that an independent purpose contributes; it does not "
        "prove fulfilment, transfer authority or replace local coverage.")


def read_catalogue(root: Path) -> tuple[dict[str, dict], list[str]]:
    """Catalogue entries by model id, and problems with the catalogue itself."""
    path = root / CATALOGUE
    if not path.is_file():
        return {}, []
    try:
        document = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, UnicodeError, json.JSONDecodeError):
        return {}, [f"{CATALOGUE} is not readable JSON"]
    entries, problems = {}, []
    for entry in document.get("models", []) if isinstance(document, dict) else []:
        model_id = entry.get("model_id") if isinstance(entry, dict) else None
        provider = entry.get("provider") if isinstance(entry, dict) else None
        if not isinstance(model_id, str) or not MODEL_ID.fullmatch(model_id):
            problems.append("a catalogue entry has no valid model_id")
            continue
        if model_id in entries:
            problems.append(f"model {model_id} is listed twice")
            continue
        if not isinstance(provider, dict) or provider.get("kind") not in PROVIDER_KINDS or not isinstance(provider.get("path"), str):
            problems.append(f"model {model_id} needs provider kind local-folder with a path")
            continue
        entries[model_id] = entry
    return entries, problems


class Source:
    """One model opened read-only at one time, or the reason it could not be."""

    def __init__(self, model_id: str, status: str, message: str = "", loaded=None, time: dict | None = None,
                 location: str | None = None):
        self.model_id, self.status, self.message = model_id, status, message
        self.loaded, self.time, self.location = loaded, time or {}, location

    def report(self) -> dict:
        data = {"status": self.status, "location": self.location}
        if self.message:
            data["message"] = self.message
        if self.time:
            data["time"] = {key: value for key, value in self.time.items() if key != "source_digests"}
        return data


def _read_only_state(root: Path, cutoff: dict | None, now):
    """(loaded, time) of a provider at a cutoff, reading files only."""
    from scl.chronology import Journal, loaded_at, reconstruct, semantic_state, state_digest
    from scl.storage import JsonStorage

    storage = JsonStorage(root)
    loaded = storage.load()
    entries = Journal(storage).entries()
    if cutoff is None:
        time = {"mode": "current", "transaction": None, "recorded_at": None}
        if entries:
            matches = state_digest(semantic_state(loaded)) == entries[-1]["state_digest"]
            time.update(transaction=entries[-1]["seq"] if matches else None,
                        recorded_at=entries[-1]["recorded_at"] if matches else None)
            if not matches:
                time["unrecorded_changes"] = True
        return loaded, time, None
    recorded = reconstruct(semantic_state(loaded), entries, cutoff, now)
    if recorded["status"] != "resolved":
        return None, recorded["cutoff"], recorded["message"]
    return loaded_at(loaded, recorded["state"]), recorded["cutoff"], None


def open_source(consumer_root: Path, catalogue: dict, model_id: str, cutoff: dict | None, now) -> Source:
    entry = catalogue.get(model_id)
    if entry is None:
        return Source(model_id, "not-authorised", "This model is not in the consumer's catalogue, so it is not read.")
    raw = entry["provider"]["path"]
    location = raw
    root = (consumer_root / raw).resolve() if not Path(raw).is_absolute() else Path(raw)
    try:
        if not root.is_dir():
            return Source(model_id, "missing", "The provider location does not exist.", location=location)
        if (root / ".scl" / "transaction.json").exists():
            return Source(model_id, "unavailable", "The provider has an interrupted write; it is not read or repaired from here.",
                          location=location)
        config = json.loads((root / "imk.json").read_text(encoding="utf-8"))
        served = config.get("model_id")
        if served != model_id:
            return Source(model_id, "identity-mismatch", f"The provider serves model {served!r}, not {model_id!r}.", location=location)
        loaded, time, problem = _read_only_state(root, cutoff, now)
    except PermissionError:
        return Source(model_id, "denied", "Access to the provider was denied.", location=location)
    except (OSError, UnicodeError, json.JSONDecodeError, KeyError, ServiceError) as exc:
        return Source(model_id, "unavailable", f"The provider could not be read ({type(exc).__name__}).", location=location)
    if problem:
        return Source(model_id, "unavailable", problem, time=time, location=location)
    return Source(model_id, "resolved", loaded=loaded, time=time, location=location)


def _successor(loaded, record_id: str) -> str | None:
    for rel in loaded.relationships:
        if isinstance(rel, dict) and rel.get("type") == "supersedes" and rel.get("to") == record_id:
            return rel.get("from")
    return None


def _entity(source: Source, entity: str, cutoff: dict | None) -> tuple[str, dict | None, str]:
    """status, record body, message for one external Intent."""
    if source.status != "resolved":
        return source.status, None, source.message
    node = source.loaded.by_id.get(entity)
    if node is None:
        return "absent", None, ("Not in the model at this time." if cutoff else "Not in the model.")
    if node.get("type") != "Intent":
        return "type-mismatch", node, f"The record is a {node.get('type')}, not an Intent."
    if node.get("status") == "retired":
        successor = _successor(source.loaded, entity)
        return "retired", node, f"Retired; successor {successor}." if successor else "Retired; no successor is recorded."
    return "resolved", node, ""


def contributions(loaded, to: str | None = None) -> list[dict]:
    return [rel for rel in loaded.relationships if isinstance(rel, dict) and rel.get("type") == CONTRIBUTES
            and qualified(rel.get("from")) and (to is None or rel.get("to") == to)]


def resolve_collective(loaded, consumer_root: Path, cutoff: dict | None, now, intent: str | None = None,
                       max_depth: int = 8, max_nodes: int = 200) -> dict:
    own = loaded.model_identity
    if not own:
        raise ServiceError("federation.identity", "Declare model_id in imk.json before resolving a collective view.")
    catalogue, catalogue_problems = read_catalogue(consumer_root)
    sources: dict[str, Source] = {}
    nodes: dict[str, dict] = {}
    edges: list[dict] = []
    cycles: list[list[str]] = []
    truncated: list[str] = []

    def source(model_id: str) -> Source:
        if model_id not in sources:
            sources[model_id] = open_source(consumer_root, catalogue, model_id, cutoff, now)
        return sources[model_id]

    pending = []
    for rel in contributions(loaded, intent):
        target = f"{own}::{rel['to']}"
        body = loaded.by_id.get(rel["to"], {})
        nodes.setdefault(target, {"model": own, "entity": rel["to"], "status": "local", "name": body.get("name"),
                                  "paths": [[target]], "contributes_to": [], "contributors": []})
        edges.append({"id": rel["id"], "owner": own, "from": rel["from"], "to": target})
        pending.append((rel["from"], [target, rel["from"]], 1))
    while pending:
        key, path, depth = pending.pop(0)
        model_id, entity = qualified(key)
        if key in nodes:
            if path not in nodes[key]["paths"]:
                nodes[key]["paths"].append(path)
            continue
        if len(nodes) >= max_nodes:
            truncated.append(f"node limit {max_nodes} reached before {key}")
            continue
        status, body, message = _entity(source(model_id), entity, cutoff)
        node = {"model": model_id, "entity": entity, "status": status, "paths": [path], "contributes_to": [], "contributors": []}
        if body is not None:
            node.update(name=body.get("name"), description=body.get("description"))
        if message:
            node["message"] = message
        nodes[key] = node
        if status != "resolved":
            continue
        for rel in contributions(sources[model_id].loaded, entity):
            nxt = rel["from"]
            target = f"{model_id}::{entity}"
            edges.append({"id": rel["id"], "owner": model_id, "from": nxt, "to": target})
            if nxt in path:
                cycles.append(path[path.index(nxt):] + [nxt])
                continue
            if depth + 1 > max_depth:
                truncated.append(f"depth limit {max_depth} reached at {nxt}")
                continue
            pending.append((nxt, path + [nxt], depth + 1))
    unique_edges = {(edge["owner"], edge["id"]): edge for edge in edges}
    for edge in unique_edges.values():
        if edge["from"] in nodes:
            nodes[edge["from"]]["contributes_to"].append(edge["to"])
        if edge["to"] in nodes:
            nodes[edge["to"]]["contributors"].append(edge["from"])
    findings = [{"rule": "federation.catalogue", "message": problem} for problem in catalogue_problems]
    for key, node in sorted(nodes.items()):
        if node["status"] not in {"local", "resolved"}:
            findings.append({"rule": f"federation.{node['status']}", "record": key, "message": node.get("message", "")})
    return {
        "root": own,
        "nodes": [nodes[key] | {"id": key} for key in sorted(nodes)],
        "edges": sorted(unique_edges.values(), key=lambda edge: (edge["owner"], edge["id"])),
        "sources": {model_id: source.report() for model_id, source in sorted(sources.items())},
        "cycles": cycles,
        "truncated": truncated,
        "findings": findings,
        "complete": not findings and not truncated,
        "note": NOTE,
    }


def _meaning(node: dict | None, projection: dict | None) -> dict | None:
    from scl.foundations import project_record

    if node is None:
        return None
    if projection:
        return project_record(node, projection)
    metadata = {k: v for k, v in (node.get("metadata") or {}).items() if k not in {"provenance"}}
    return {**{k: v for k, v in node.items() if k != "metadata"}, "metadata": metadata}


def review_contributions(loaded, entries: list[dict], consumer_root: Path, now, since: dict | None = None) -> dict:
    """For each consumer-owned contribution, compare the supplier's Intent then and now.

    "Then" is when the consumer last recorded the link (its own journal), or
    an explicit `since`. Each supplier is read at that time through its own
    history. Nothing is changed.
    """
    from scl.chronology import format_time, parse_time
    from scl.domain import dependants
    from scl.foundations import semantic_projection

    if not loaded.model_identity:
        raise ServiceError("federation.identity", "Declare model_id in imk.json before reviewing contributions.")
    catalogue, problems = read_catalogue(consumer_root)
    rows = []
    for rel in contributions(loaded):
        model_id, entity = qualified(rel["from"])
        recorded = next((entry for entry in reversed(entries)
                         if any(c["kind"] == "relationships" and c["id"] == rel["id"] for c in entry["changes"])), None)
        if since is not None:
            then_cutoff = since
        elif recorded is not None:
            moment = parse_time(recorded["recorded_at"])
            then_cutoff = {"requested": recorded["recorded_at"], "timezone": None, "kind": "instant", "bound": moment}
        else:
            then_cutoff = None
        now_source = open_source(consumer_root, catalogue, model_id, None, now)
        now_status, now_body, now_message = _entity(now_source, entity, None)
        row = {"relationship": rel["id"], "from": rel["from"], "to": rel["to"],
               "linked_at": recorded["recorded_at"] if recorded else None,
               "compared_from": format_time(then_cutoff["bound"]) if then_cutoff else None,
               "supplier_now": now_source.report(), "status_now": now_status}
        if now_status not in {"resolved", "retired"}:
            row.update(result="unknown", reason=now_message or "The supplier cannot be read now.")
            rows.append(row)
            continue
        if now_status == "retired":
            row.update(result="retired", reason=now_message, review=True)
        if then_cutoff is None:
            row.setdefault("result", "unknown")
            row.setdefault("reason", "The consumer has no recorded time for this link; pass since to compare.")
            rows.append(row)
            continue
        then_source = open_source(consumer_root, catalogue, model_id, then_cutoff, now)
        then_status, then_body, then_message = _entity(then_source, entity, then_cutoff)
        row["supplier_then"] = then_source.report()
        if then_body is None:
            row.setdefault("result", "unknown")
            row.setdefault("reason", "The supplier's Intent at that time is not available: " + (then_message or then_status) + ".")
            rows.append(row)
            continue
        projection = semantic_projection(now_source.loaded)
        before, after = _meaning(then_body, projection), _meaning(now_body, projection)
        changed = sorted(key for key in set(before) | set(after) if before.get(key) != after.get(key))
        if "metadata" in changed:
            changed.remove("metadata")
            old_md, new_md = before.get("metadata") or {}, after.get("metadata") or {}
            changed += sorted(f"metadata.{k}" for k in set(old_md) | set(new_md) if old_md.get(k) != new_md.get(k))
        row["changed_fields"] = changed
        then_tx, now_tx = then_source.time.get("transaction"), now_source.time.get("transaction")
        row["supplier_transactions_since"] = (now_tx - then_tx) if isinstance(then_tx, int) and isinstance(now_tx, int) else None
        if "result" not in row:
            if changed:
                row.update(result="affected", review=True,
                           reason="The supplier's Intent changed meaning since then; review this contribution.")
            else:
                row.update(result="unaffected", reason="The supplier's Intent has the same meaning; other supplier changes do not touch it.")
        if row.get("review"):
            row["local_dependants"] = dependants(loaded, [rel["to"]])
        rows.append(row)
    return {"model": loaded.model_identity, "contributions": rows,
            "findings": [{"rule": "federation.catalogue", "message": p} for p in problems],
            "note": "Review only: nothing is rebound or rewritten in either model."}
