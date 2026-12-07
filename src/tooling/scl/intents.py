"""Recursive intent coverage and product readiness (#64).

Structural validity (model.structural_findings) asks whether the graph is
well formed. This report asks a different question: for each Intent, how is
it covered, and is everything it is refined into realised? It keeps three
things apart:

- coverage: direct Outcomes, Outcomes of subordinate Intents, both or none;
- traceability: each covering Outcome reaches a Model that a Requirement
  specifies;
- readiness: every leaf purpose in the subtree is covered by a traceable
  Outcome, no Intent in it declares a gap, and no refinement cycle touches it.

Reachability is evidence of traceability, not proof that a parent's purpose
is sufficiently fulfilled; that stays a matter for review. Retired records
are not part of the active graph. Only local delivers and refines count:
an external contribution is not local coverage.
"""
from __future__ import annotations

from scl.model import refinement_cycles

NOTE = ("product_ready reports intent coverage readiness. Structural conformance and fulfilment "
        "require their own validation and review.")


def _active(node) -> bool:
    return isinstance(node, dict) and node.get("status") != "retired"


def intent_coverage(loaded, root: str | None = None) -> dict:
    by_id = {node["id"]: node for node in loaded.nodes if isinstance(node, dict) and isinstance(node.get("id"), str)}
    intents = sorted(rid for rid, node in by_id.items() if node.get("type") == "Intent" and _active(node))
    intent_set = set(intents)
    parents: dict[str, list[str]] = {}
    children: dict[str, list[str]] = {rid: [] for rid in intents}
    direct: dict[str, list[str]] = {rid: [] for rid in intents}
    served_by: dict[str, list[str]] = {}
    specified: set[str] = set()
    for rel in loaded.relationships:
        if not isinstance(rel, dict):
            continue
        kind, source, target = rel.get("type"), rel.get("from"), rel.get("to")
        if not (_active(by_id.get(source)) and _active(by_id.get(target))):
            continue
        if kind == "refines" and source in intent_set and target in intent_set:
            parents.setdefault(source, []).append(target)
            children[target].append(source)
        elif kind == "delivers" and target in intent_set and by_id[source].get("type") == "Outcome":
            direct[target].append(source)
        elif kind == "serves" and by_id[source].get("type") == "Model":
            served_by.setdefault(target, []).append(source)
        elif kind == "specifies" and by_id[source].get("type") == "Requirement":
            specified.add(target)
    for table in (children, direct):
        for key in table:
            table[key] = sorted(set(table[key]))
    cycles = refinement_cycles({key: sorted(set(value)) for key, value in parents.items()})
    cyclic = {item for cycle in cycles for item in cycle}

    def traceable(outcome: str) -> bool:
        models = served_by.get(outcome, [])
        return bool(models) and all(model in specified for model in models)

    def gap(intent: str) -> str:
        metadata = by_id[intent].get("metadata") if isinstance(by_id[intent].get("metadata"), dict) else {}
        return str(metadata.get("gaps") or "").strip()

    def subtree(intent: str) -> list[str]:
        seen, pending = {intent}, [intent]
        while pending:
            for child in children.get(pending.pop(), []):
                if child not in seen:
                    seen.add(child)
                    pending.append(child)
        return sorted(seen)

    rows = []
    chosen = intents if root is None else subtree(root)
    for intent in chosen:
        members = subtree(intent)
        descendants = [item for item in members if item != intent]
        descendant_outcomes: dict[str, list[str]] = {}
        for item in descendants:
            for outcome in direct[item]:
                descendant_outcomes.setdefault(outcome, []).append(item)
        leaves = [item for item in members if not children[item]]
        uncovered = [item for item in leaves if not direct[item] and not gap(item)]
        declared = [item for item in members if gap(item)]
        untraced = sorted({outcome for item in members for outcome in direct[item] if not traceable(outcome)})
        has_direct, has_descendant = bool(direct[intent]), bool(descendant_outcomes)
        coverage = "both" if has_direct and has_descendant else "direct" if has_direct else "descendant" if has_descendant else "none"
        blocked = sorted(set(members) & cyclic)
        rows.append({
            "id": intent,
            "status": by_id[intent].get("status"),
            "parents": sorted(set(parents.get(intent, []))),
            "children": children[intent],
            "leaf": not children[intent],
            "coverage": coverage,
            "direct_outcomes": direct[intent],
            "descendant_outcomes": {key: sorted(set(value)) for key, value in sorted(descendant_outcomes.items())},
            "declared_gaps": {item: gap(item) for item in declared},
            "uncovered_leaves": uncovered,
            "untraced_outcomes": untraced,
            "in_cycle": blocked,
            "product_ready": not (uncovered or declared or untraced or blocked),
        })
    return {"intents": rows, "cycles": cycles, "note": NOTE}
