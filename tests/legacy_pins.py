"""Legacy pins as pre-existing data (#69).

Pins are no longer authored and foundation snapshots are no longer minted.
A project upgraded from the earlier candidate can still hold both. These
helpers write them to disk exactly as that candidate did, so tests can prove
that existing pins are still read, refused when corrupt, and migrated
explicitly. They bypass the service on purpose: this is legacy input, not
authoring.
"""
from __future__ import annotations

import hashlib
import json
from pathlib import Path

from scl.domain import canonical
from scl.foundations import current_foundation_revision, foundation_contract, semantic_projection
from scl.storage import JsonStorage


def archive(root: Path, foundation: str = "foundation-shared") -> str:
    """Write the foundation's current meaning as a legacy archive; return its digest."""
    loaded = JsonStorage(root).load()
    payload = canonical(foundation_contract(loaded, foundation, semantic_projection(loaded)))
    digest = hashlib.sha256(payload).hexdigest()
    path = root / "revisions" / f"{digest}.json"
    path.parent.mkdir(exist_ok=True)
    if not path.exists():
        path.write_bytes(payload)
    return digest


def meaning(root: Path, foundation: str = "foundation-shared") -> str | None:
    """Digest of a foundation's current meaning, without writing anything."""
    return current_foundation_revision(JsonStorage(root).load(), foundation)


def install_pin(root: Path, realisation: str, revision: str, compatibility: str = "compatible",
                foundation: str = "foundation-shared") -> None:
    """Put a legacy pin on the realisation's reference, directly in the stored links."""
    path = root / JsonStorage(root).config["model"] / "relationships" / "links.json"
    links = json.loads(path.read_text(encoding="utf-8"))
    rid = f"{realisation}-references-{foundation}"
    links = [link for link in links if link.get("id") != rid]
    links.append({"id": rid, "type": "references", "from": realisation, "to": foundation,
                  "rationale": "The realisation pins a chosen foundation contract.",
                  "pin": {"revision": revision, "compatibility": compatibility}})
    links.sort(key=lambda link: link["id"])
    path.write_text(json.dumps(links, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")


def legacy_archives(root: Path, before) -> dict:
    """Simulate the earlier candidate's minting for one commit, as legacy data.

    `before` is the model loaded just before the commit. For each foundation
    whose meaning changed, write the previous and the new archive and return
    them as that candidate reported them. Returns {} when nothing changed.
    """
    after = JsonStorage(root).load()
    projection = semantic_projection(after)
    if projection is None:
        return {}
    ids = lambda loaded: {n["id"] for n in loaded.nodes if isinstance(n, dict) and n.get("type") == "Foundation"}
    changed, current = {}, {}
    for foundation in sorted(ids(before) | ids(after)):
        payloads = {}
        for key, loaded in (("before", before), ("after", after)):
            if foundation in ids(loaded):
                payloads[key] = canonical(foundation_contract(loaded, foundation, semantic_projection(loaded) or projection))
        if foundation in ids(after):
            current[foundation] = hashlib.sha256(payloads["after"]).hexdigest()
        if payloads.get("before") == payloads.get("after"):
            continue
        entry = {"before": None, "after": None}
        for key, payload in payloads.items():
            digest = hashlib.sha256(payload).hexdigest()
            entry[key] = digest
            (root / "revisions").mkdir(exist_ok=True)
            (root / "revisions" / f"{digest}.json").write_bytes(payload)
        changed[foundation] = entry
    if not changed:
        return {}
    info = {"foundations": changed, "current": current}
    if len(changed) == 1:
        info.update(next(iter(changed.values())))
    return info
