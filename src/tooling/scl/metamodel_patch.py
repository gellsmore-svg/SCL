"""Allowlisted amendments of a customised metamodel through normal governance."""
from __future__ import annotations

from dataclasses import asdict, replace
import hashlib
import json

from scl.bootstrap import shipped_metamodel
from scl.contracts import ServiceError
from scl.foundations import PROJECTION_KEY, context_view, resolve_revision
from scl.model import Loaded, active_version
from scl.storage import json_bytes

PATCH = "add_shipped_semantic_projection"


def _unique_json_members(pairs):
    result = dict(pairs)
    if len(result) != len(pairs):
        raise ServiceError("metamodel.patch", "Duplicate JSON members require explicit metamodel review.")
    return result


def _projection_patch(loaded: Loaded) -> tuple[Loaded, dict]:
    if active_version(loaded) != "2.1.0" or loaded.metamodel_bytes is None:
        raise ServiceError("metamodel.patch", "The projection patch needs an existing iomr-evolved 2.1.0 metamodel.")
    original = loaded.metamodel_bytes
    metamodel = json.loads(original.decode("utf-8"), object_pairs_hook=_unique_json_members)
    if PROJECTION_KEY in metamodel:
        raise ServiceError("metamodel.patch", "The projection patch requires the semantic_projection member to be absent.")
    projection = json.loads(shipped_metamodel("2.1.0"))[PROJECTION_KEY]
    metamodel[PROJECTION_KEY] = projection

    # Insert a single member before the closing brace. Keep the original bytes
    # of every member, including number spellings and consumer formatting.
    # Use the file's own line terminator, so a CRLF metamodel does not acquire
    # bare LF lines that git normalisation would rewrite after review.
    newline = b"\r\n" if b"\r\n" in original else b"\n"
    offset = len(original.rstrip()[:-1].rstrip())
    member = newline.join(json_bytes({PROJECTION_KEY: projection}).splitlines()[1:-1]).rstrip()
    candidate_bytes = original[:offset] + b"," + newline + member + original[offset:]
    candidate = replace(loaded, metamodel=metamodel, metamodel_write=candidate_bytes)
    change = {
        "op": "amend_metamodel",
        "patch": PATCH,
        "base_sha256": hashlib.sha256(loaded.metamodel_bytes).hexdigest(),
        "candidate_sha256": hashlib.sha256(candidate.metamodel_write).hexdigest(),
        "foundations": sorted(record_id for record_id, record in loaded.by_id.items() if record.get("type") == "Foundation"),
    }
    return candidate, change


def _unchanged_legacy_refusal(loaded, links, old, new) -> bool:
    if any(view is None or view.get("rule") != "revision.partial" or view.get("complete") is not False
           for view in (old, new)):
        return False
    for link in links:
        doc, rule, _ = resolve_revision(loaded.root, link["pin"]["revision"])
        if rule or doc is None or not doc.get("legacy"):
            return False
        if doc["records"].get(link["to"], {}).get("type") != "Foundation":
            return False
    bookkeeping = {"identity", "local_revision"}
    return ({k: v for k, v in old.items() if k not in bookkeeping}
            == {k: v for k, v in new.items() if k not in bookkeeping})


def _check_pins(before: Loaded, candidate: Loaded) -> list[str]:
    """Refuse a patch that could change what an existing pin resolves to.

    A legacy pin whose pinned revision already cannot be resolved (revision.partial:
    the snapshot lacks relationships and later fields, so no historical view is
    returned) resolves to nothing before and after the patch. The patch cannot change
    that, so such pins are reported, not treated as a change of meaning. Every pin that
    does resolve keeps the existing protection. Returns the unresolvable pins.
    """
    pinned = [link for link in before.relationships if isinstance(link, dict) and link.get("type") == "references"
              and isinstance(link.get("pin"), dict) and isinstance(link.get("from"), str)]
    realisations = sorted({link["from"] for link in pinned})
    compatible = {link["from"] for link in pinned if link["pin"].get("compatibility") == "compatible"}
    unresolvable = []
    for realisation in realisations:
        old, new = context_view(before, realisation), context_view(candidate, realisation)
        links = [link for link in pinned if link["from"] == realisation]
        if _unchanged_legacy_refusal(before, links, old, new):
            unresolvable.append(realisation)
            continue
        if realisation in compatible:
            raise ServiceError(
                "metamodel.pin_semantics",
                "Without the current projection, the model cannot establish that a compatible pin keeps the same comparison semantics. Review it separately.",
                realisation,
            )
        if old != new:
            raise ServiceError(
                "metamodel.pin_semantics",
                "The projection would change a pinned context. Review the existing pin separately.",
                realisation,
            )
    return unresolvable


def projection_patch_plan(loaded: Loaded) -> dict:
    from scl.domain import candidate_findings

    plan = {"change": None, "findings": [], "writes": False}
    try:
        candidate, change = _projection_patch(loaded)
        plan["unresolvable_pins"] = _check_pins(loaded, candidate)
        findings = candidate_findings(candidate)
    except ServiceError as exc:
        findings = exc.findings
    if not findings:
        plan["change"] = change
    plan["findings"] = [asdict(finding) for finding in findings]
    return plan


def amend_metamodel(loaded: Loaded, change: dict) -> None:
    candidate, expected = _projection_patch(loaded)
    if set(change) != set(expected) or change["patch"] != PATCH:
        raise ServiceError("metamodel.patch", f"Only {PATCH} with explicit hashes and foundation scope is supported.")
    if change["base_sha256"] != expected["base_sha256"]:
        raise ServiceError("metamodel.patch_base", "The metamodel bytes differ from the reviewed base.", retryable=True)
    if change["candidate_sha256"] != expected["candidate_sha256"]:
        raise ServiceError("metamodel.patch_candidate", "The patch does not reproduce the proposed metamodel digest.")
    if change["foundations"] != expected["foundations"]:
        raise ServiceError("metamodel.patch_scope", "The proposal must enumerate the exact sorted foundation scope.")
    _check_pins(loaded, candidate)
    loaded.metamodel = candidate.metamodel
    loaded.metamodel_write = candidate.metamodel_write
