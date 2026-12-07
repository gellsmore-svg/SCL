"""Load an IOMR model and check the chain."""

from __future__ import annotations

import json
import re
from dataclasses import dataclass, field
from pathlib import Path

from scl.findings import Finding

TYPE_PREFIX = {
    "Intent": "intent-",
    "Outcome": "outcome-",
    "Model": "model-",
    "Requirement": "requirement-",
    "Actor": "actor-",
    "System": "system-",
    "Policy": "policy-",
    "Decision": "decision-",
    "Project": "project-",
    "Proposition": "proposition-",
    "Foundation": "foundation-",
    "Realisation": "realisation-",
    "Domain": "domain-",
    "Linkage": "linkage-",
}

# Relationship legality. "same" means both ends share a type. "any" means any
# declared node type. Constrains may land on any node.
SAME = "same"
ANY_TARGET = "any"
LEGAL = {
    "delivers": {("Outcome", "Intent")},
    "serves": {("Model", "Outcome")},
    "specifies": {("Requirement", "Model")},
    "refines": SAME,
    "involves": {("Model", "Actor"), ("Model", "System")},
    "constrains": {("Policy", ANY_TARGET), ("Decision", ANY_TARGET), ("Requirement", ANY_TARGET)},
    "depends_on": ANY_TARGET,
    "supersedes": SAME,
    "belongs_to": ANY_TARGET,
}

CHAIN = ("Intent", "Outcome", "Model", "Requirement")
UP = {"delivers", "serves", "specifies", "refines"}
BASIS = {"stated", "derived", "inferred"}
STATUS = {"implemented", "partial", "planned", "proposed", "retired"}
INTERACTION = {"human-system", "system-system"}
SUPPORTED_METAMODEL = ("iomr-evolved", "2.0.0")
SUPPORTED_METAMODELS = {("iomr-evolved", "2.0.0"), ("iomr-evolved", "2.1.0")}
TYPES_20 = {
    "Intent", "Outcome", "Model", "Requirement", "Actor", "System", "Policy", "Decision", "Project",
}
TYPES_21 = TYPES_20 | {"Proposition", "Foundation", "Realisation", "Domain", "Linkage"}
# Domain membership is for chain and participant records. Organisational
# records are contexts, not members, so they are not legal owned_by sources.
_OWNED = {(kind, "Domain") for kind in TYPES_21 if kind not in {"Foundation", "Realisation", "Domain", "Linkage"}}
# contributes_to: an external Intent (model::record) contributes to a local
# Intent. Checked separately, because one endpoint is in another model.
CONTRIBUTES = "contributes_to"
QUALIFIED = re.compile(r"([a-z0-9][a-z0-9.-]*)::([a-z][a-z0-9-]*)")
MODEL_ID = re.compile(r"[a-z0-9][a-z0-9.-]*")
LEGAL_21 = {**LEGAL, "references": {("Realisation", "Foundation")}, "owned_by": _OWNED, CONTRIBUTES: "external"}


def qualified(value) -> tuple[str, str] | None:
    """(model id, record id) of a qualified external endpoint, or None."""
    match = QUALIFIED.fullmatch(value) if isinstance(value, str) else None
    return (match.group(1), match.group(2)) if match else None


def _contribution_findings(rel: dict, rel_id: str, by_id: dict, own: str | None) -> list[Finding]:
    findings = []
    external = qualified(rel.get("from"))
    target = by_id.get(rel.get("to")) if isinstance(rel.get("to"), str) else None
    if own is None or not MODEL_ID.fullmatch(own):
        findings.append(Finding("federation.identity", "A model with contributes_to must declare a model_id in imk.json", rel_id))
    if external is None:
        findings.append(Finding("rel.legality", "contributes_to starts at an external Intent written model::record; a local purpose uses refines", rel_id))
    elif own is not None and external[0] == own:
        findings.append(Finding("rel.legality", "contributes_to must start in another model; a local purpose uses refines", rel_id))
    if target is None:
        findings.append(Finding("rel.legality", "contributes_to must end at a local record", rel_id))
    elif target.get("type") != "Intent":
        findings.append(Finding("rel.legality", f"contributes_to ends at an Intent, not {target.get('type')}", rel_id))
    return findings



def allowed_types(version: str) -> set[str]:
    if version == "2.1.0":
        return set(TYPES_21)
    return set(TYPES_20)


def legal_for(version: str) -> dict:
    if version == "2.1.0":
        return LEGAL_21
    return LEGAL


def project_metamodel(root: Path) -> tuple[str, str]:
    try:
        config = _read_json(root / "imk.json")
        meta = _read_json(root / config["model"] / "metamodel.json")
        return (str(meta.get("name")), str(meta.get("version")))
    except (OSError, json.JSONDecodeError, TypeError, KeyError):
        return SUPPORTED_METAMODEL


def active_version(loaded: Loaded) -> str:
    meta = loaded.metamodel
    if isinstance(meta, dict) and meta.get("name") and meta.get("version"):
        pair = (str(meta.get("name")), str(meta.get("version")))
    else:
        pair = project_metamodel(loaded.root)
    if pair in SUPPORTED_METAMODELS:
        return pair[1]
    return "2.0.0"


@dataclass
class Loaded:
    root: Path
    nodes: list[dict] = field(default_factory=list)
    relationships: list[dict] = field(default_factory=list)
    sources: list[dict] = field(default_factory=list)
    expect: list = field(default_factory=list)
    metamodel: dict | None = None
    model_location: str = "meta/iomr-model"
    questions: list[dict] = field(default_factory=list)
    captures: dict[str, str] = field(default_factory=dict)
    questions_changed: bool = False
    model_identity: str | None = None
    authoring: dict[str, list[dict]] = field(default_factory=dict)
    unchecked_sources: set[str] = field(default_factory=set)
    # Set only by a reviewed migrate_metamodel change; storage then writes
    # imk.json and metamodel.json from the shipped metamodel.
    config_changed: bool = False

    @property
    def by_id(self) -> dict[str, dict]:
        found: dict[str, dict] = {}
        for node in self.nodes:
            if isinstance(node, dict) and isinstance(node.get("id"), str) and node["id"]:
                found[node["id"]] = node
        return found


def find_root(start: Path | None = None) -> Path:
    current = (start or Path.cwd()).resolve()
    for candidate in [current, *current.parents]:
        if (candidate / "imk.json").is_file():
            return candidate
    raise SystemExit("imk.json not found")


def _read_json(path: Path):
    return json.loads(path.read_text(encoding="utf-8"))


def _collect(directory: Path, include_slices: bool) -> list[dict]:
    if not directory.is_dir():
        return []
    records: list[dict] = []
    for path in sorted(directory.glob("*.json")):
        sliced = path.name.startswith("slice-")
        if sliced and not include_slices:
            continue
        if not sliced and include_slices:
            continue
        data = _read_json(path)
        if isinstance(data, list):
            records.extend(data)
        else:
            records.append(data)
    return records


def _load_questions(root: Path) -> list[dict]:
    from scl.questions import parse_questions, questions_path

    path = questions_path(root)
    if not path.is_file():
        return []
    return parse_questions(path.read_text(encoding="utf-8"))


def path_part(evidence: str) -> str:
    if not isinstance(evidence, str) or ":" not in evidence:
        return ""
    _alias, rest = evidence.split(":", 1)
    return rest.partition("#")[0]


def load_model(root: Path, include_slices: bool = False) -> Loaded:
    config = _read_json(root / "imk.json")
    model_dir = root / config["model"]
    nodes = _collect(model_dir / "nodes", include_slices=False)
    relationships = _collect(model_dir / "relationships", include_slices=False)
    if include_slices:
        nodes.extend(_collect(model_dir / "nodes", include_slices=True))
        relationships.extend(_collect(model_dir / "relationships", include_slices=True))
    return Loaded(
        root=root,
        model_location=config["model"],
        nodes=nodes,
        relationships=relationships,
        sources=list(config.get("sources") or []),
        expect=list(config.get("expect") or []),
        questions=_load_questions(root),
        model_identity=config.get("model_id") if isinstance(config.get("model_id"), str) else None,
    )


def _pairs(rule, from_type: str, to_type: str) -> bool:
    if rule == SAME:
        return from_type == to_type
    if rule == ANY_TARGET:
        return True
    for source, target in rule:
        if source != from_type:
            continue
        if target in (ANY_TARGET, to_type):
            return True
    return False


def contained_path(root: Path, relative: str) -> Path | None:
    """Resolve a repository-relative path. Symlinks and `..` may not leave the root."""
    if not isinstance(relative, str) or not relative.strip():
        return None
    if relative.startswith(("/", "\\")):
        return None
    root_resolved = root.resolve()
    candidate = (root_resolved / relative).resolve()
    try:
        candidate.relative_to(root_resolved)
    except ValueError:
        return None
    return candidate


def metamodel_findings(root: Path) -> list[Finding]:
    """The project must declare the one supported metamodel, and the file must match."""
    imk_path = root / "imk.json"
    if not imk_path.is_file():
        return [Finding("metamodel.identity", "imk.json is missing")]
    try:
        config = _read_json(imk_path)
    except json.JSONDecodeError:
        return [Finding("metamodel.identity", "metamodel configuration is not valid JSON")]
    if not isinstance(config, dict):
        return [Finding("metamodel.identity", "metamodel configuration must be a JSON object")]
    try:
        model_dir = contained_path(root, config.get("model", ""))
    except (ValueError, AttributeError):
        model_dir = None
    meta_path = model_dir / "metamodel.json" if model_dir else root / "missing-metamodel"
    if not meta_path.is_file():
        return [Finding("metamodel.identity", "imk.json or metamodel.json is missing")]
    try:
        meta = _read_json(meta_path)
    except json.JSONDecodeError:
        return [Finding("metamodel.identity", "metamodel configuration is not valid JSON")]
    if not isinstance(meta, dict):
        return [Finding("metamodel.identity", "metamodel configuration must be a JSON object")]
    declared = (config.get("metamodel"), config.get("metamodelVersion"))
    actual = (meta.get("name"), meta.get("version"))
    findings: list[Finding] = []
    if declared != actual:
        findings.append(
            Finding(
                "metamodel.identity",
                f"declared {declared[0]} {declared[1]} does not match metamodel {actual[0]} {actual[1]}",
            )
        )
    if actual not in SUPPORTED_METAMODELS:
        findings.append(Finding("metamodel.identity", "supported metamodels are iomr-evolved 2.0.0 and 2.1.0"))
    return findings


def _evidence_finding(
    root: Path,
    sources: dict[str, dict],
    evidence: str,
    record_id: str,
    captured: str | None = None,
    check_anchor: bool = True,
) -> Finding | None:
    if not isinstance(evidence, str) or ":" not in evidence:
        return Finding("ref.evidence", "evidence must be alias:path#anchor", record_id)
    alias, rest = evidence.split(":", 1)
    source = sources.get(alias)
    if source is None:
        return Finding("ref.evidence", f"unknown source alias {alias}", record_id)
    source_path = source.get("path")
    if not isinstance(source_path, str) or contained_path(root, source_path) is None:
        return Finding("context.external", "declared source path escapes the repository", record_id)
    path_part, sep, anchor = rest.partition("#")
    if path_part != source_path:
        return Finding("ref.evidence", f"path does not match declared source {source_path}", record_id)
    file_path = contained_path(root, path_part)
    if file_path is None:
        return Finding("context.external", "evidence path escapes the repository", record_id)
    if not sep or not anchor:
        return Finding("ref.evidence", "evidence is missing #anchor", record_id)
    line_anchor = anchor.startswith("L") and anchor[1:2].isdigit()
    if line_anchor:
        body = anchor[1:]
        if "-L" in body:
            start_s, end_s = body.split("-L", 1)
        else:
            start_s = end_s = body
        if not start_s.isdigit() or not end_s.isdigit():
            return Finding("ref.evidence", "malformed line anchor", record_id)
        start, end = int(start_s), int(end_s)
        if start < 1 or start > end:
            return Finding("ref.evidence", f"line anchor {anchor} is outside {path_part}", record_id)
    if not check_anchor:
        return None
    if captured is None:
        if not file_path.is_file():
            return Finding("ref.evidence", f"cited file does not exist: {path_part}", record_id)
        text = file_path.read_text(encoding="utf-8")
    else:
        text = captured
    if line_anchor:
        if end > len(text.splitlines()):
            return Finding("ref.evidence", f"line anchor {anchor} is outside {path_part}", record_id)
        return None
    if anchor not in text:
        return Finding("ref.evidence", f"anchor not found in {path_part}: {anchor}", record_id)
    return None


def refinement_cycles(parents: dict[str, list[str]]) -> list[list[str]]:
    """Each distinct refines cycle once, as a path that returns to its start."""
    state: dict[str, int] = {}
    found: list[list[str]] = []
    seen_cycles: set[frozenset] = set()
    for start in sorted(parents):
        if state.get(start):
            continue
        stack = [(start, iter(sorted(parents.get(start, []))))]
        path = [start]
        state[start] = 1
        while stack:
            node, children = stack[-1]
            child = next(children, None)
            if child is None:
                stack.pop()
                path.pop()
                state[node] = 2
                continue
            if state.get(child) == 1:
                cycle = path[path.index(child):] + [child]
                key = frozenset(cycle)
                if key not in seen_cycles:
                    seen_cycles.add(key)
                    found.append(cycle)
            elif not state.get(child):
                state[child] = 1
                path.append(child)
                stack.append((child, iter(sorted(parents.get(child, [])))))
    return found


def _reaches_intent(start: str, by_id: dict[str, dict], outgoing: dict[str, list[tuple[str, str]]]) -> bool:
    seen = set()
    stack = [start]
    while stack:
        current = stack.pop()
        if current in seen:
            continue
        seen.add(current)
        node = by_id.get(current)
        if node and node.get("type") == "Intent":
            return True
        for _kind, target in outgoing.get(current, []):
            stack.append(target)
    return False


def _metadata(node: dict, findings: list[Finding], record_id: str) -> dict:
    metadata = node.get("metadata")
    if metadata is None:
        return {}
    if not isinstance(metadata, dict):
        findings.append(Finding("record.shape", "metadata must be an object", record_id))
        return {}
    return metadata


def structural_findings(loaded: Loaded, *, check_archives: bool = True) -> list[Finding]:
    findings: list[Finding] = []
    if loaded.metamodel is None:
        findings.extend(metamodel_findings(loaded.root))
    else:
        pair = (loaded.metamodel.get("name"), loaded.metamodel.get("version"))
        if pair not in SUPPORTED_METAMODELS:
            findings.append(Finding("metamodel.identity", "supported metamodels are iomr-evolved 2.0.0 and 2.1.0"))
    version = active_version(loaded)
    allowed = allowed_types(version)
    legal = legal_for(version)
    by_id = loaded.by_id
    sources = {}
    for item in loaded.sources:
        if isinstance(item, dict) and isinstance(item.get("alias"), str):
            sources[item["alias"]] = item

    ids = [node.get("id") for node in loaded.nodes if isinstance(node, dict) and isinstance(node.get("id"), str)]
    if len(ids) != len(set(ids)):
        findings.append(Finding("record.id-prefix", "duplicate record ids in the model"))

    usable: list[dict] = []
    for node in loaded.nodes:
        if not isinstance(node, dict):
            findings.append(Finding("record.shape", "record is not an object"))
            continue
        record_id = node.get("id")
        if not isinstance(record_id, str) or not record_id.strip():
            findings.append(Finding("record.shape", "record is missing id"))
            continue
        usable.append(node)

    for node in usable:
        kind_name = node.get("type")
        prefix = TYPE_PREFIX.get(kind_name)
        record_id = str(node.get("id", ""))
        if prefix is None:
            findings.append(Finding("record.id-prefix", f"unknown type {kind_name}", record_id))
        elif kind_name not in allowed:
            findings.append(Finding("record.id-prefix", f"unknown type {kind_name} for iomr-evolved {version}", record_id))
        elif not record_id.startswith(prefix):
            findings.append(Finding("record.id-prefix", f"id must start with {prefix}", record_id))
        metadata = _metadata(node, findings, record_id)
        if node.get("type") == "Requirement":
            acceptance = metadata.get("acceptance")
            if not isinstance(acceptance, str) or not acceptance.strip():
                findings.append(Finding("record.acceptance", "Requirement requires metadata.acceptance", record_id))
        basis = metadata.get("basis")
        if basis not in BASIS:
            findings.append(Finding("status.discipline", "metadata.basis must be stated, derived, or inferred", record_id))
        status = node.get("status")
        if status is not None and status not in STATUS:
            findings.append(Finding("status.discipline", f"unknown status {status}", record_id))
        if status == "partial" and not str(metadata.get("gaps") or "").strip():
            findings.append(Finding("status.discipline", "partial records require metadata.gaps", record_id))
        if status == "implemented" and not metadata.get("evidence"):
            findings.append(Finding("status.discipline", "implemented records require evidence", record_id))
        if loaded.sources and node.get("type") in CHAIN and not metadata.get("evidence"):
            findings.append(Finding("ref.unevidenced", "chain record has no evidence", record_id))
        evidence = metadata.get("evidence") or []
        if not isinstance(evidence, list):
            findings.append(Finding("record.shape", "metadata.evidence must be a list", record_id))
            evidence = []
        for item in evidence:
            captured = loaded.captures.get(path_part(item))
            found = _evidence_finding(
                loaded.root,
                sources,
                item,
                record_id,
                captured=captured if isinstance(captured, str) else None,
                check_anchor=not isinstance(item, str) or item.partition(":")[0] not in loaded.unchecked_sources,
            )
            if found:
                findings.append(found)
        if node.get("type") == "Outcome" and not str(metadata.get("measure") or "").strip():
            findings.append(Finding("expect.measure", "Outcome requires metadata.measure", record_id))

    outgoing: dict[str, list[tuple[str, str]]] = {}
    incoming_involves: dict[str, list[str]] = {}
    refines: list[dict] = []
    relationship_ids = set()
    illegal_ids: set[str] = set()
    for rel in loaded.relationships:
        if not isinstance(rel, dict):
            findings.append(Finding("record.shape", "relationship is not an object"))
            continue
        rel_id = str(rel.get("id", ""))
        if not rel_id or rel_id in relationship_ids:
            findings.append(Finding("rel.identity", "relationship id is missing or duplicated", rel_id))
        relationship_ids.add(rel_id)
        kind = rel.get("type")
        source_id = rel.get("from")
        target_id = rel.get("to")
        rationale = rel.get("rationale") or ""
        if not isinstance(rationale, str) or len(rationale.strip()) < 20:
            findings.append(Finding("rel.rationale", "rationale must be at least 20 characters", rel_id))
        if kind == CONTRIBUTES and CONTRIBUTES in legal:
            found = _contribution_findings(rel, rel_id, by_id, loaded.model_identity)
            findings.extend(found)
            if found:
                illegal_ids.add(rel_id)
            continue
        source = by_id.get(source_id) if isinstance(source_id, str) else None
        target = by_id.get(target_id) if isinstance(target_id, str) else None
        if source is None or target is None:
            findings.append(Finding("rel.legality", "relationship endpoint is missing", rel_id))
            continue
        rule = legal.get(kind)
        if rule is None:
            findings.append(Finding("rel.legality", f"unknown relationship type {kind}", rel_id))
            continue
        target_type = target["type"]
        if rule != ANY_TARGET and not _pairs(rule, source["type"], target_type):
            findings.append(
                Finding(
                    "rel.legality",
                    f"{kind} does not allow {source['type']} -> {target_type}",
                    rel_id,
                )
            )
            illegal_ids.add(rel_id)
            continue
        if kind in UP:
            outgoing.setdefault(source_id, []).append((kind, target_id))
        if kind == "involves":
            incoming_involves.setdefault(target_id, []).append(source_id)
        if kind == "refines":
            refines.append(rel)

    for node in usable:
        if node.get("type") in ("Outcome", "Model", "Requirement"):
            if not _reaches_intent(node["id"], by_id, outgoing):
                findings.append(Finding("trace.reach-intent", "record does not trace up to an Intent", node["id"]))

    good_rels = [
        rel
        for rel in loaded.relationships
        if isinstance(rel, dict) and str(rel.get("id", "")) not in illegal_ids
    ]
    delivered = {rel["to"] for rel in good_rels if rel.get("type") == "delivers"}
    served = {rel["to"] for rel in good_rels if rel.get("type") == "serves"}
    specified = {rel["to"] for rel in good_rels if rel.get("type") == "specifies"}
    recursive = version == "2.1.0"
    # Candidate: an Intent is covered directly, by an active refining Intent
    # (coverage is delegated and each leaf is checked), or by an explicit
    # declared gap (discovery). A silent gap stays invalid. 2.0.0 unchanged.
    refined_by = {
        rel["to"] for rel in good_rels
        if rel.get("type") == "refines" and by_id.get(rel.get("from"), {}).get("type") == "Intent"
        and by_id.get(rel.get("from"), {}).get("status") != "retired"
    }
    for node in usable:
        kind = node.get("type")
        if kind == "Intent" and node["id"] not in delivered:
            if not recursive:
                findings.append(Finding("trace.coverage", "Intent has no Outcome", node["id"]))
            elif (node.get("status") != "retired" and node["id"] not in refined_by
                  and not str(_metadata(node, [], node["id"]).get("gaps") or "").strip()):
                findings.append(Finding("trace.coverage",
                                        "Intent has no Outcome, no refining Intent and no declared gap (metadata.gaps)",
                                        node["id"]))
        if kind == "Outcome" and node["id"] not in served:
            findings.append(Finding("trace.coverage", "Outcome has no Model", node["id"]))
        if kind == "Model" and node["id"] not in specified:
            findings.append(Finding("trace.coverage", "Model has no Requirement", node["id"]))

    parents: dict[str, list[str]] = {}
    for rel in refines:
        parents.setdefault(rel["from"], []).append(rel["to"])
    vector_ids = {
        node["id"]
        for node in usable
        if node.get("type") == "Outcome" and _metadata(node, [], node["id"]).get("measurement") == "vector"
    }

    def depth(record_id: str, seen: set[str]) -> int:
        chain = parents.get(record_id) or []
        if not chain:
            return 1
        if record_id in seen:
            return 99
        seen.add(record_id)
        deepest = 1
        for parent_id in chain:
            deepest = max(deepest, 1 + depth(parent_id, seen))
        seen.remove(record_id)
        return deepest

    if recursive:
        # Candidate: Intent refinement is an acyclic multi-parent graph with no
        # fixed depth. Cycles are reported as cycles; other types keep the
        # two-level limit. Iterative, so a deep or wide graph cannot exhaust recursion.
        cycles = refinement_cycles(parents)
        for cycle in cycles:
            findings.append(Finding("refines.cycle", "refines forms a cycle: " + " -> ".join(cycle), cycle[0]))
        cyclic = {item for cycle in cycles for item in cycle}
        for record_id in parents:
            if by_id.get(record_id, {}).get("type") == "Intent" or record_id in cyclic:
                continue
            if depth(record_id, set()) > 2:
                findings.append(Finding("refines.discipline", "refines nesting is deeper than 2 levels", record_id))
    else:
        for record_id in parents:
            if depth(record_id, set()) > 2:
                findings.append(Finding("refines.discipline", "refines nesting is deeper than 2 levels", record_id))
    for rel in refines:
        if rel["from"] in vector_ids or rel["to"] in vector_ids:
            findings.append(
                Finding(
                    "refines.discipline",
                    "Outcome decomposition is distinct from vector measurement",
                    rel.get("id", ""),
                )
            )

    rels = good_rels
    for node in usable:
        if node.get("type") != "Model":
            continue
        raw_interaction = node.get("interaction")
        if raw_interaction is None:
            interaction: set[str] = set()
        elif not isinstance(raw_interaction, list) or not all(isinstance(item, str) for item in raw_interaction):
            findings.append(Finding("model.participants", "interaction must be a list of known values", node["id"]))
            interaction = set()
        else:
            interaction = set(raw_interaction)
            unknown = sorted(interaction - INTERACTION)
            if unknown:
                findings.append(
                    Finding(
                        "model.participants",
                        "unsupported interaction " + ", ".join(unknown),
                        node["id"],
                    )
                )
        involved = []
        for rel in rels:
            if rel.get("type") == "involves" and rel.get("from") == node["id"] and rel.get("to") in by_id:
                involved.append(by_id[rel["to"]])
        actors = [item for item in involved if item["type"] == "Actor"]
        systems = [item for item in involved if item["type"] == "System"]
        involved_ids = {item["id"] for item in involved}
        if "human-system" in interaction and (not actors or not systems):
            findings.append(Finding("model.participants", "human-system needs at least one Actor and one System", node["id"]))
        if "system-system" in interaction and len(systems) < 2:
            findings.append(Finding("model.participants", "system-system needs at least two Systems", node["id"]))
        if not interaction:
            findings.append(Finding("model.participants", "Model is missing interaction", node["id"]))
        steps = node.get("steps") or []
        if not isinstance(steps, list):
            findings.append(Finding("record.shape", "steps must be a list", node["id"]))
            steps = []
        from scl.cairn import STEP_NAME, step_token

        seen_tokens: set[str] = set()
        number = 0
        for index, step in enumerate(steps):
            if not isinstance(step, dict):
                findings.append(Finding("record.shape", f"step {index} is not an object", node["id"]))
                continue
            number += 1
            if not str(step.get("message") or "").strip():
                findings.append(Finding("model.steps", f"step {index} is missing message", node["id"]))
            step_name = step.get("name")
            if step_name is not None:
                if not isinstance(step_name, str) or STEP_NAME.fullmatch(step_name) is None:
                    findings.append(Finding("model.steps", f"step {index} name is not a token", node["id"]))
            if isinstance(step_name, str) and step_name.strip():
                token = step_token(step_name.strip(), f"step-{number}")
            else:
                token = step_token(str(step.get("message") or ""), f"step-{number}")
            if token in seen_tokens:
                findings.append(Finding("model.steps", f"duplicate step name {token}", node["id"]))
            else:
                seen_tokens.add(token)
            binds = step.get("binds")
            if binds is not None:
                if not isinstance(binds, list) or not all(isinstance(item, str) and item.strip() for item in binds):
                    findings.append(Finding("cairn.bind", f"step {index} binds must be requirement ids", node["id"]))
                else:
                    for bind in binds:
                        target = by_id.get(bind)
                        if target is None or target.get("type") != "Requirement":
                            findings.append(
                                Finding("cairn.bind", f"step {index} binds an unknown requirement {bind}", node["id"])
                            )
            for end in ("from", "to"):
                participant = step.get(end)
                if participant not in involved_ids:
                    findings.append(
                        Finding("model.steps", f"step {index} {end} is not linked with involves", node["id"])
                    )

    intent_reaching = {
        node["id"]
        for node in usable
        if node.get("type") == "Model" and _reaches_intent(node["id"], by_id, outgoing)
    }
    for node in usable:
        kind = node.get("type")
        if kind in ("Actor", "System"):
            models = incoming_involves.get(node["id"], [])
            if not any(model_id in intent_reaching for model_id in models):
                findings.append(Finding("trace.coverage", "participant is not involved in a model that reaches an Intent", node["id"]))
        if kind in ("Policy", "Decision"):
            linked = [
                rel.get("to")
                for rel in rels
                if rel.get("type") == "constrains" and rel.get("from") == node["id"]
            ]
            if not linked:
                findings.append(Finding("trace.coverage", "policy or decision does not constrain anything", node["id"]))
        if kind == "Project":
            owned = [
                rel.get("from")
                for rel in rels
                if rel.get("type") == "belongs_to" and rel.get("to") == node["id"]
            ]
            if not any(by_id.get(item, {}).get("type") == "Intent" for item in owned):
                findings.append(Finding("trace.coverage", "Project has no Intent", node["id"]))

    known = set(by_id)
    for item in loaded.expect:
        if item not in known:
            findings.append(Finding("expect.missing", f"expected record {item} is absent", str(item)))
    if version == "2.1.0":
        from scl.foundations import extension_findings

        findings.extend(extension_findings(loaded, check_archives=check_archives))
    return findings
