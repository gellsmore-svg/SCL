"""Synthetic 2.1.0 project: research, book, delivery and verification."""

from __future__ import annotations

import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SCHEMA = ROOT / "src" / "schemas" / "iomr-metamodel-2.1.0.json"
EXAMPLE = ROOT / "src" / "examples" / "coherent-foundations"
RATIONALE = "This relationship is explicit, reviewable and long enough to be stored."
PROPOSITION = "Worship, scripture and narrative together state one proposition that none of the pairs states alone."


def _dump(path: Path, value) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(value, indent=2, sort_keys=True, ensure_ascii=False) + "\n", encoding="utf-8")


def _record(record_id: str, kind: str, name: str, description: str, **extra) -> dict:
    metadata = {"basis": "stated"}
    metadata.update(extra.pop("metadata", {}))
    record = {
        "id": record_id,
        "type": kind,
        "name": name,
        "description": description,
        "status": "planned",
        "metadata": metadata,
    }
    record.update(extra)
    return record


def _link(kind: str, source: str, target: str, **extra) -> dict:
    relationship = {
        "id": f"{source}-{kind}-{target}",
        "type": kind,
        "from": source,
        "to": target,
        "rationale": RATIONALE,
    }
    relationship.update(extra)
    return relationship


def _authority(context: str, kind: str) -> dict:
    return {"context": context, "kind": kind}


def _chain(slug: str, title: str, requirement_id: str, requirement_name: str, acceptance: str, authority: dict) -> tuple[list[dict], list[dict]]:
    base = {"authority": authority}
    nodes = [
        _record(f"intent-{slug}", "Intent", f"{title} intent", f"Why the {title} use exists.", metadata=base),
        _record(
            f"outcome-{slug}", "Outcome", f"{title} outcome", f"Observable result of the {title} use.",
            metadata={**base, "measure": f"The {title} use can be inspected without copying shared meaning."},
        ),
        _record(
            f"model-{slug}", "Model", f"{title} interaction", f"The {title} interaction with the model service.",
            metadata=base, interaction=["human-system"],
        ),
        _record(
            requirement_id, "Requirement", requirement_name,
            f"The {title} use shall keep its constraint explicit.",
            metadata={**base, "acceptance": acceptance},
        ),
    ]
    relationships = [
        _link("delivers", f"outcome-{slug}", f"intent-{slug}"),
        _link("serves", f"model-{slug}", f"outcome-{slug}"),
        _link("specifies", requirement_id, f"model-{slug}"),
        _link("involves", f"model-{slug}", "actor-author"),
        _link("involves", f"model-{slug}", "system-model"),
        _link("belongs_to", f"intent-{slug}", "project-example"),
    ]
    return nodes, relationships


def project_documents() -> dict[str, object]:
    foundation = _authority("foundation-shared", "foundation")
    research = _authority("realisation-research", "realisation")
    book = _authority("realisation-book", "realisation")
    delivery = _authority("realisation-delivery", "realisation")
    verification = _authority("realisation-verification", "realisation")
    worship = _authority("realisation-research", "realisation")
    nodes: list[dict] = [
        _record("foundation-shared", "Foundation", "Shared understanding", "Canonical context referenced by each realisation."),
        _record("realisation-research", "Realisation", "Research", "Research use of the shared understanding."),
        _record("realisation-book", "Realisation", "Book", "Publishing use of the shared understanding."),
        _record("realisation-delivery", "Realisation", "Delivery", "Software delivery consuming the shared contract."),
        _record("realisation-verification", "Realisation", "Verification", "Independent verification consuming the shared contract."),
        _record("domain-scripture", "Domain", "Scripture", "Scripture working context."),
        _record("domain-narrative", "Domain", "Narrative", "Narrative working context."),
        _record("domain-worship", "Domain", "Worship", "Worship working context."),
        _record("actor-author", "Actor", "Author", "The person who establishes or reviews context."),
        _record("system-model", "System", "Model service", "The service that stores authoritative identities."),
        _record("project-example", "Project", "Coherent example", "Synthetic research, book, delivery and verification uses."),
    ]
    relationships: list[dict] = []
    chains = [
        ("shared", "Shared", "requirement-shared-meaning", "Shared canonical meaning",
         "Given two realisations, both resolve requirement-shared-meaning and neither stores a second copy.", foundation),
        ("research", "Research", "requirement-research-local", "Research local note",
         "Given a research-only note, the shared identity is referenced and the foundation text is unchanged.", research),
        ("book", "Book", "requirement-book-local", "Book local note",
         "Given a book-only note, the shared identity is referenced and the other realisation pin is unchanged.", book),
        ("delivery", "Delivery", "requirement-delivery-local", "Delivery consumes the contract",
         "Given the shared contract, delivery resolves requirement-shared-meaning at its own pin.", delivery),
        ("verification", "Verification", "requirement-verification-local", "Verification consumes the contract",
         "Given the shared contract, verification keeps its own pin when delivery moves.", verification),
        ("worship", "Worship", "requirement-worship-local", "Worship local note",
         "Given a worship-only note, a scripture-local edit does not mark this requirement affected.", worship),
    ]
    for spec in chains:
        extra_nodes, extra_links = _chain(*spec)
        nodes.extend(extra_nodes)
        relationships.extend(extra_links)
    nodes.extend([
        _record(
            "decision-adopted-hypothesis", "Decision", "Working hypothesis",
            "An adopted hypothesis remains a hypothesis.",
            metadata={
                "basis": "stated",
                "authority": research,
                "epistemic": {
                    "statement_type": "hypothesis",
                    "warrant": {"kind": "coherence", "grounds": ["requirement-shared-meaning"]},
                    "adoption": "adopted",
                },
            },
        ),
        _record(
            "decision-compatibility-only", "Decision", "Compatibility is not proof",
            "Compatibility evidence does not adopt the claim or mark it proven.",
            metadata={
                "basis": "stated",
                "authority": book,
                "epistemic": {
                    "statement_type": "inference",
                    "warrant": {"kind": "compatibility", "grounds": []},
                    "adoption": "undetermined",
                },
            },
        ),
        _record(
            "linkage-scripture-narrative", "Linkage", "Scripture and narrative",
            "One pair surface holding two distinct meanings.",
            metadata={
                "basis": "stated",
                "endpoints": ["requirement-book-local", "requirement-research-local"],
                "relations": [
                    {"from": "requirement-research-local", "meaning": "cites", "rationale": RATIONALE, "to": "requirement-book-local"},
                    {"from": "requirement-book-local", "meaning": "illustrates", "rationale": RATIONALE, "to": "requirement-research-local"},
                ],
            },
        ),
        _record(
            "linkage-irreducible", "Linkage", "Irreducible three-domain proposition", PROPOSITION,
            metadata={
                "basis": "stated",
                "endpoints": ["requirement-book-local", "requirement-research-local", "requirement-worship-local"],
                "relations": [{
                    "meaning": PROPOSITION,
                    "participants": ["requirement-book-local", "requirement-research-local", "requirement-worship-local"],
                    "rationale": RATIONALE,
                }],
            },
        ),
    ])
    relationships.extend([
        _link("references", "realisation-research", "foundation-shared", pin={"compatibility": "exact", "revision": "rev-2026-12-06"}),
        _link("references", "realisation-book", "foundation-shared", pin={"compatibility": "compatible", "revision": "rev-2026-12-06"}),
        _link("references", "realisation-delivery", "foundation-shared", pin={"compatibility": "exact", "revision": "rev-contract-1"}),
        _link("references", "realisation-verification", "foundation-shared", pin={"compatibility": "exact", "revision": "rev-contract-0"}),
        _link("owned_by", "requirement-research-local", "domain-scripture"),
        _link("owned_by", "requirement-book-local", "domain-narrative"),
        _link("owned_by", "requirement-worship-local", "domain-worship"),
        _link("depends_on", "requirement-research-local", "requirement-shared-meaning"),
        _link("depends_on", "requirement-book-local", "requirement-shared-meaning"),
        _link("depends_on", "requirement-delivery-local", "requirement-shared-meaning"),
        _link("depends_on", "requirement-verification-local", "requirement-shared-meaning"),
        _link("constrains", "decision-adopted-hypothesis", "model-research"),
        _link("constrains", "decision-compatibility-only", "model-book"),
    ])
    nodes.sort(key=lambda item: item["id"])
    relationships.sort(key=lambda item: item["id"])
    classification = {
        "assignments": [
            {"group": "editorial.audience", "labels": ["reader"], "record": "requirement-book-local"},
            {"group": "editorial.audience", "labels": ["reader", "scholar"], "record": "requirement-research-local"},
            {"group": "research.priority", "labels": ["high"], "record": "requirement-research-local"},
        ],
        "groups": [
            {
                "entity_types": ["Requirement"],
                "id": "editorial.audience",
                "labels": ["reader", "scholar"],
                "max": 2,
                "min": 0,
                "name": "audience",
                "namespace": "editorial",
            },
            {
                "domains": ["domain-scripture"],
                "entity_types": ["Requirement"],
                "id": "research.priority",
                "labels": ["high", "low"],
                "max": 1,
                "min": 1,
                "name": "priority",
                "namespace": "research",
                "realisations": ["realisation-research"],
            },
        ],
    }
    return {
        "imk.json": {
            "expect": [],
            "metamodel": "iomr-evolved",
            "metamodelVersion": "2.1.0",
            "model": "knowledge",
            "sources": [],
        },
        "classification.json": classification,
        "knowledge/metamodel.json": json.loads(SCHEMA.read_text(encoding="utf-8")),
        "knowledge/nodes/records.json": nodes,
        "knowledge/relationships/links.json": relationships,
    }


def write_project(root: Path) -> None:
    root.mkdir(parents=True, exist_ok=True)
    for relative, value in project_documents().items():
        _dump(root / relative, value)
    questions = root / "meta" / "open-questions.md"
    questions.parent.mkdir(parents=True, exist_ok=True)
    questions.write_text(
        "# Open questions\n\nThis is the only independent list. Refer to a question by its ID.\n",
        encoding="utf-8",
    )


def write_example() -> None:
    """Write the committed fixture. Omit the question register.

    The SCL repository allows one open-questions file, meta/open-questions.md.
    A copy used as its own project root must add that header before validate_model.
    """
    for relative, value in project_documents().items():
        _dump(EXAMPLE / relative, value)
    questions = EXAMPLE / "meta" / "open-questions.md"
    if questions.is_file():
        questions.unlink()
    meta = EXAMPLE / "meta"
    if meta.is_dir() and not any(meta.iterdir()):
        meta.rmdir()
