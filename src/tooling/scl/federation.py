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

from collections import deque
from datetime import datetime
import json
import stat
from pathlib import Path

from scl.contracts import ServiceError
from scl.model import CONTRIBUTES, MODEL_ID, _contribution_findings, qualified, refinement_cycles

CATALOGUE = "federation.json"
NOTE = ("Each model is read at the requested time through its own recorded history; times are per source, "
        "not one global snapshot. A contribution states that an independent purpose contributes; it does not "
        "prove fulfilment, transfer authority or replace local coverage.")


def read_catalogue(root: Path) -> tuple[dict[str, dict], list[str]]:
    """Catalogue entries by model id, and problems with the catalogue itself."""
    path = root / CATALOGUE
    try:
        if path.is_symlink():
            return {}, [f"{CATALOGUE} must be a local file"]
        document = json.loads(path.read_text(encoding="utf-8"))
    except FileNotFoundError:
        return {}, []
    except (OSError, UnicodeError, json.JSONDecodeError):
        return {}, [f"{CATALOGUE} is not readable JSON"]
    if not isinstance(document, dict) or not isinstance(document.get("models"), list):
        return {}, [f"{CATALOGUE} must contain a models array"]
    entries, problems = {}, []
    for entry in document["models"]:
        model_id = entry.get("model_id") if isinstance(entry, dict) else None
        provider = entry.get("provider") if isinstance(entry, dict) else None
        if not isinstance(model_id, str) or not MODEL_ID.fullmatch(model_id):
            problems.append("a catalogue entry has no valid model_id")
            continue
        if model_id in entries:
            problems.append(f"model {model_id} is listed twice")
            continue
        if not isinstance(provider, dict) or provider.get("kind") != "local-folder" or not isinstance(provider.get("path"), str) or not provider["path"].strip():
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
        self.records = loaded.by_id if loaded is not None else {}

    def report(self) -> dict:
        data = {"status": self.status, "location": self.location}
        if self.message:
            data["message"] = self.message
        if self.time:
            data["time"] = {key: value for key, value in self.time.items() if key != "source_digests"}
        return data


def _provider_fingerprint(storage) -> dict:
    """Track actual model inputs and atomic replacements without creating a lock."""
    from scl.chronology import Journal
    from scl.questions import questions_path

    relative_model = storage.model.relative_to(storage.root)
    journal = Journal(storage)
    names = {"imk.json", f"{relative_model}/metamodel.json", ".scl", ".scl/transaction.json",
             f"{relative_model}/nodes", f"{relative_model}/relationships", journal.relative,
             questions_path(storage.root).relative_to(storage.root).as_posix()}
    for name in sorted(names):
        storage.path(name)
    for group in ("nodes", "relationships"):
        names.update(storage.model_paths(group))
    history = storage.path(journal.relative)
    if history.is_dir():
        names.update(path.relative_to(storage.root).as_posix() for path in history.glob("*.jsonl"))
    fingerprint = {}
    for name in sorted(names):
        try:
            value = storage.path(name).stat()
        except FileNotFoundError:
            continue
        if name == ".scl/transaction.json":
            raise ServiceError("federation.busy", "A provider transaction is in progress or interrupted.")
        if not (stat.S_ISREG(value.st_mode) or stat.S_ISDIR(value.st_mode)):
            raise ServiceError("federation.path", "A provider data path is not a regular file or directory.")
        fingerprint[name] = (value.st_ino, value.st_size, value.st_mtime_ns, value.st_ctime_ns)
    return fingerprint


def _read_only_state(root: Path, cutoff: dict | None, now):
    """Read one consistent provider state, without recovery or provider writes."""
    from scl.chronology import Journal, current_time, format_time, loaded_at, reconstruct, semantic_state, state_digest, verify
    from scl.storage import JsonStorage

    storage = JsonStorage(root)
    before = _provider_fingerprint(storage)
    loaded = storage.load()
    entries = Journal(storage).entries()
    after = JsonStorage(root)
    if after.config != storage.config or before != _provider_fingerprint(after):
        raise ServiceError("federation.busy", "The provider changed during the read; retry.")
    observed = {"observed_at": format_time(now)}
    problems = verify(entries)
    if problems:
        return None, observed, "The provider journal does not verify: " + problems[0]
    state = semantic_state(loaded)
    if cutoff is None:
        matches = not entries or entries[-1]["state_digest"] == state_digest(state)
        time = current_time(entries if matches else [], entries[-1]["committed_revision"] if entries and matches else None)
        if not matches:
            time["unrecorded_changes"] = True
        return loaded, time | observed, None
    recorded = reconstruct(state, entries, cutoff, now)
    time = recorded["cutoff"] | observed
    if recorded["status"] != "resolved":
        return None, time, recorded["message"]
    return loaded_at(loaded, recorded["state"]), time, None


def _overlay_proposal(root: Path, loaded, proposal_id: str):
    """Apply one open proposal in memory. Nothing is written."""
    from scl.domain import apply_changes, digest
    from scl.storage import JsonStorage

    storage = JsonStorage(root)
    before = _provider_fingerprint(storage)
    try:
        proposal = storage.read_proposal(proposal_id)
    except ServiceError as exc:
        return None, exc.findings[0].message
    if proposal.get("state") not in {"proposed", "approved"}:
        return None, "Only an open proposal has a candidate to inspect."
    if proposal.get("base_revision") != digest(storage.snapshot()):
        return None, "The proposal's base is not the live model; rebase it with update_proposal, then inspect it."
    try:
        candidate, _impact = apply_changes(loaded, proposal, "pending-review")
    except ServiceError as exc:
        return None, exc.findings[0].message
    if before != _provider_fingerprint(storage):
        return None, "The provider changed during the read; retry."
    return candidate, None


def open_source(consumer_root: Path, catalogue: dict, model_id: str, cutoff: dict | None, now: datetime,
                proposal_id: str | None = None) -> Source:
    entry = catalogue.get(model_id)
    if entry is None:
        return Source(model_id, "not-authorised", "This model is not in the consumer's catalogue, so it is not read.")
    location = entry["provider"]["path"]
    try:
        root = (consumer_root / location).resolve()
        if not stat.S_ISDIR(root.stat().st_mode):
            return Source(model_id, "missing", "The provider location is not a directory.", location=location)
        loaded, time, problem = _read_only_state(root, cutoff, now)
    except FileNotFoundError:
        return Source(model_id, "missing", "The provider location or its configuration does not exist.", location=location)
    except PermissionError:
        return Source(model_id, "denied", "Access to the provider was denied.", location=location)
    except ServiceError as exc:
        return Source(model_id, "unavailable", exc.findings[0].message, location=location)
    except (OSError, ValueError, KeyError, TypeError, AttributeError, RuntimeError) as exc:
        return Source(model_id, "unavailable", f"The provider could not be read ({type(exc).__name__}).", location=location)
    if problem:
        return Source(model_id, "unavailable", problem, time=time, location=location)
    if loaded.model_identity != model_id:
        return Source(model_id, "identity-mismatch", f"The provider serves model {loaded.model_identity!r}, not {model_id!r}.",
                      location=location)
    if proposal_id is not None:
        overlaid, overlay_problem = _overlay_proposal(root, loaded, proposal_id)
        if overlay_problem:
            return Source(model_id, "unavailable", overlay_problem, time=time, location=location)
        loaded = overlaid
        time = {**time, "proposal_id": proposal_id}
    return Source(model_id, "resolved", loaded=loaded, time=time, location=location)


def _successor(loaded, record_id: str) -> str | None:
    for rel in loaded.relationships:
        if isinstance(rel, dict) and rel.get("type") == "supersedes" and rel.get("to") == record_id:
            return rel.get("from")
    return None


def _entity(source: Source, entity: str, cutoff: dict | None, *, intent_only: bool = True) -> tuple[str, dict | None, str]:
    """status, record body, message for one external Intent."""
    if source.status != "resolved":
        return source.status, None, source.message
    node = source.records.get(entity)
    if node is None:
        return "absent", None, ("Not in the model at this time." if cutoff else "Not in the model.")
    if intent_only and node.get("type") != "Intent":
        return "type-mismatch", node, f"The record is a {node.get('type')}, not an Intent."
    if node.get("status") == "retired":
        successor = _successor(source.loaded, entity)
        return "retired", node, f"Retired; successor {successor}." if successor else "Retired; no successor is recorded."
    return "resolved", node, ""


# A node in one of these states has no readable record, so a scope holding one
# cannot be compared. Retired and type-mismatched records are read and compared.
_UNREADABLE = {"missing", "denied", "unavailable", "not-authorised", "identity-mismatch", "absent"}


def _supplier_scope(graph: dict, start: str, consumer: str | None):
    """The supplier's own dependency scope in a collective graph, or None if unreadable.

    Edges the consumer owns are the consumer's, not the supplier's, so the
    scope is what the supplier Intent reaches without crossing them. A cycle
    back through the consumer therefore never pulls the consumer's other
    contributions (and their retirements or unavailable providers) into a
    supplier's review.
    """
    if graph["truncated"] or any(f.get("rule") == "federation.catalogue" for f in graph["findings"]):
        return None
    edges = [edge for edge in graph["edges"] if edge["owner"] != consumer]
    neighbours: dict[str, set[str]] = {}
    for edge in edges:
        neighbours.setdefault(edge["from"], set()).add(edge["to"])
        neighbours.setdefault(edge["to"], set()).add(edge["from"])
    reached, pending = {start}, [start]
    while pending:
        for other in neighbours.get(pending.pop(), ()):
            if other not in reached:
                reached.add(other)
                pending.append(other)
    nodes = [node for node in graph["nodes"] if node["id"] in reached]
    if any(node["status"] in _UNREADABLE for node in nodes):
        return None
    return [edge for edge in edges if edge["from"] in reached and edge["to"] in reached], nodes


def contributions(loaded, to: str | None = None) -> list[dict]:
    return [rel for rel in loaded.relationships if isinstance(rel, dict) and rel.get("type") == CONTRIBUTES
            and qualified(rel.get("from")) and (to is None or rel.get("to") == to)]


def _dependencies(loaded) -> dict[str, list[dict]]:
    by_target: dict[str, list[dict]] = {}
    records = loaded.by_id
    for rel in loaded.relationships:
        if not isinstance(rel, dict):
            continue
        parent, child = rel.get("to"), rel.get("from")
        if not isinstance(parent, str) or not isinstance(child, str):
            continue
        kind = rel.get("type")
        if kind == "depends_on":
            parent, child = child, parent
        elif kind == "refines":
            body = records.get(child, {})
            if records.get(parent, {}).get("type") != "Intent" or body.get("status") == "retired":
                continue
        elif kind != CONTRIBUTES:
            continue
        by_target.setdefault(parent, []).append(rel)
    return by_target


def _representative_paths(roots, adjacency, max_depth):
    paths = {root: [[root]] for root in roots}
    queue = deque(path for values in paths.values() for path in values)
    while queue:
        path = queue.popleft()
        if len(path) > max_depth:
            continue
        for child in adjacency.get(path[-1], ()):
            existing = paths.setdefault(child, [])
            if child not in path and len(existing) < 2:
                extended = path + [child]
                if extended not in existing:
                    existing.append(extended)
                    queue.append(extended)
    return paths


def resolve_collective(loaded, consumer_root: Path, cutoff: dict | None, now, intent: str | None = None,
                       max_depth: int = 8, max_nodes: int = 200, *, supplier_proposals: dict | None = None,
                       root_source: Source | None = None, authority: dict | None = None,
                       consumer_source: Source | None = None, observations: dict | None = None) -> dict:
    own = loaded.model_identity
    if not own:
        raise ServiceError("federation.identity", "Declare model_id in imk.json before resolving a collective view.")
    catalogue, catalogue_problems = read_catalogue(consumer_root) if authority is None else (authority, [])
    sources = {own: root_source or Source(own, "resolved", loaded=loaded)}
    if consumer_source is not None:
        sources[consumer_source.model_id] = consumer_source
    indices = {}
    nodes: dict[str, dict] = {}
    edges: dict[tuple, dict] = {}
    adjacency: dict[str, list[str]] = {}
    truncated: set[str] = set()
    max_edges = 4 * max_nodes
    invalid_contributions = []

    def source(model_id: str) -> Source:
        if model_id not in sources:
            proposal_id = (supplier_proposals or {}).get(model_id)
            sources[model_id] = open_source(consumer_root, catalogue, model_id, cutoff, now, proposal_id=proposal_id)
        return sources[model_id]

    targets = [intent] if intent is not None else sorted({rel["to"] for rel in loaded.relationships
                                                         if isinstance(rel, dict) and rel.get("type") == CONTRIBUTES
                                                         and isinstance(rel.get("to"), str)})
    if len(targets) > max_nodes:
        truncated.add(f"node limit {max_nodes} reached")
    roots = [f"{own}::{target}" for target in targets[:max_nodes]]
    scheduled = set(roots)
    intent_keys = set(roots)
    pending = deque((root, 0) for root in roots)
    while pending:
        key, depth = pending.popleft()
        model_id, entity = key.split("::", 1)
        provider = source(model_id)
        status, body, message = _entity(provider, entity, cutoff, intent_only=key in intent_keys)
        node = {"model": model_id, "entity": entity, "status": "local" if model_id == own and status == "resolved" else status,
                "contributes_to": [], "contributors": []}
        if body is not None:
            node.update(type=body.get("type"), name=body.get("name"), description=body.get("description"))
        if message:
            node["message"] = message
        nodes[key] = node
        if status != "resolved":
            continue
        if model_id not in indices:
            indices[model_id] = _dependencies(provider.loaded)
        for rel in indices[model_id].get(entity, ()):
            kind = rel["type"]
            if kind == CONTRIBUTES:
                invalid = _contribution_findings(rel, rel.get("id", ""), provider.records, model_id)
                if invalid:
                    if len(invalid_contributions) < max_edges:
                        invalid_contributions.append({"rule": "federation.contribution", "record": key,
                                                      "message": invalid[0].message})
                    continue
            incoming = kind != "depends_on"
            child = rel["from"] if incoming else rel["to"]
            nxt = child if kind == CONTRIBUTES and qualified(child) else f"{model_id}::{child}"
            if nxt not in scheduled and depth >= max_depth:
                truncated.add(f"depth limit {max_depth} reached")
                continue
            if nxt not in scheduled and len(scheduled) >= max_nodes:
                truncated.add(f"node limit {max_nodes} reached")
                continue
            edge_key = (model_id, rel.get("id"), kind, nxt, key)
            if edge_key not in edges and len(edges) >= max_edges:
                truncated.add(f"edge limit {max_edges} reached")
                break
            edges[edge_key] = {"id": rel.get("id"), "owner": model_id, "type": kind,
                               "from": nxt if incoming else key, "to": key if incoming else nxt,
                               "rationale": rel.get("rationale")}
            adjacency.setdefault(key, []).append(nxt)
            if kind != "depends_on":
                intent_keys.add(nxt)
            if nxt not in scheduled:
                scheduled.add(nxt)
                pending.append((nxt, depth + 1))
    if observations is not None:
        observations.update(sources)
    paths = _representative_paths(roots, adjacency, max_depth)
    for key, node in nodes.items():
        node["paths"] = paths.get(key, [])
    for edge in edges.values():
        if edge["type"] == CONTRIBUTES:
            nodes[edge["from"]]["contributes_to"].append(edge["to"])
            nodes[edge["to"]]["contributors"].append(edge["from"])
    findings = [{"rule": "federation.catalogue", "message": problem} for problem in catalogue_problems]
    for model_id, proposal_id in sorted((supplier_proposals or {}).items()):
        opened = sources.get(model_id)
        applied = opened is not None and opened.time.get("proposal_id") == proposal_id
        if not applied and (opened is None or opened.status == "resolved"):
            findings.append({"rule": "federation.overlay", "record": model_id,
                             "message": "The requested proposal was not read because this model was not opened."})
    findings.extend(invalid_contributions)
    if intent is None and any(not isinstance(rel.get("to"), str) for rel in loaded.relationships
                              if isinstance(rel, dict) and rel.get("type") == CONTRIBUTES):
        findings.append({"rule": "federation.target", "message": "A contribution needs a local Intent target."})
    for key, node in sorted(nodes.items()):
        if key in intent_keys and node["status"] in {"local", "resolved"} and node.get("type") != "Intent":
            node.update(status="type-mismatch", message="This relationship needs an Intent.")
        if node["status"] not in {"local", "resolved"}:
            findings.append({"rule": f"federation.{node['status']}", "record": key, "message": node.get("message", "")})
    return {
        "root": own,
        "nodes": [nodes[key] | {"id": key} for key in sorted(nodes)],
        "edges": sorted(edges.values(), key=lambda edge: (edge["owner"], str(edge["id"]))),
        "sources": {model_id: provider.report() for model_id, provider in sorted(sources.items()) if model_id != own},
        "cycles": refinement_cycles(adjacency),
        "truncated": sorted(truncated),
        "findings": findings,
        "complete": not findings and not truncated,
        "paths_policy": "Up to two representative paths per node within the requested depth.",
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
    from scl.chronology import format_time, loaded_at, parse_time, reconstruct, semantic_state, verify
    from scl.domain import dependants
    from scl.foundations import semantic_projection

    if not loaded.model_identity:
        raise ServiceError("federation.identity", "Declare model_id in imk.json before reviewing contributions.")
    catalogue, problems = read_catalogue(consumer_root)
    from scl.chronology import state_digest

    integrity = verify(entries)
    if not integrity and entries and state_digest(semantic_state(loaded)) != entries[-1]["state_digest"]:
        integrity = ["the current model differs from the last recorded state"]
    rows = []
    for rel in contributions(loaded):
        model_id, entity = qualified(rel["from"])
        recorded = next((entry for entry in reversed(entries if not integrity else [])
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
        if then_cutoff is None or integrity or problems:
            row.setdefault("result", "unknown")
            row.setdefault("reason", "The consumer journal does not verify." if integrity else
                           "The consumer catalogue is invalid." if problems else
                           "The consumer has no recorded time for this link; pass since to compare.")
            rows.append(row)
            continue
        then_source = open_source(consumer_root, catalogue, model_id, then_cutoff, now)
        then_status, then_body, then_message = _entity(then_source, entity, then_cutoff)
        row["supplier_then"] = then_source.report()
        if then_status not in {"resolved", "retired"}:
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
            current_consumer = Source(loaded.model_identity, "resolved", loaded=loaded)
            historical = reconstruct(semantic_state(loaded), entries, then_cutoff, now)
            past_consumer = (Source(loaded.model_identity, "resolved", loaded=loaded_at(loaded, historical["state"]))
                             if historical["status"] == "resolved" else
                             Source(loaded.model_identity, "unavailable", historical["message"]))
            comparisons = []
            for provider, when, consumer in ((then_source, then_cutoff, past_consumer), (now_source, None, current_consumer)):
                observations = {}
                graph = resolve_collective(provider.loaded, consumer_root, when, now, entity,
                                           root_source=provider, authority=catalogue, consumer_source=consumer, observations=observations)
                scope = _supplier_scope(graph, rel["from"], loaded.model_identity)
                if scope is None:
                    comparisons.append(None)
                    continue
                dependencies, scoped_nodes = scope
                meanings = {}
                for item in scoped_nodes:
                    if item["id"] in {rel["from"], f"{loaded.model_identity}::{rel['to']}"}:
                        continue
                    node_provider = observations[item["model"]]
                    meanings[item["id"]] = _meaning(node_provider.records[item["entity"]],
                                                     semantic_projection(node_provider.loaded))
                comparisons.append((dependencies, meanings))
            if changed or (None not in comparisons and comparisons[0] != comparisons[1]):
                row.update(result="affected", review=True,
                           reason="The supplier's Intent or its dependencies changed; review this contribution.")
            elif None in comparisons:
                row.update(result="unknown", reason="The supplier dependency scope is not available at both times.")
            else:
                row.update(result="unaffected", reason="The supplier's scoped intent and dependencies are unchanged.")
        if row.get("review"):
            row["local_dependants"] = dependants(loaded, [rel["to"]])
        rows.append(row)
    return {"model": loaded.model_identity, "contributions": rows,
            "findings": [{"rule": "federation.catalogue", "message": p} for p in problems],
            "note": "Historical supplier state is reconstructed at the consumer cutoff. observed_at is the current read time."}
