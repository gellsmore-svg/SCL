"""Read-only verifier for independently trusted CI. NEVER import candidate code.

Run this module from a pinned, protected checkout, supplying the untrusted tree
only as data. It replays reviewed proposals and compares file maps. Pass
`--allowed-signers` only when the host requires a detached ML-DSA signature.
"""
from __future__ import annotations

import argparse
import json
from datetime import timedelta
import tempfile
from pathlib import Path

from scl.approval import ReviewerApproval
from scl.chronology import (
    CLASSIFICATION_FORMAT, SEGMENT_ENTRIES, Journal, build_entry, classification_entry, parse_time, verify,
)
from scl.contracts import ServiceError, result
from scl.domain import apply_changes, candidate_findings, digest
from scl.export import generated_findings
from scl.findings import Finding
from scl.storage import JsonStorage


def verify_transition(base: Path, candidate: Path, verifier) -> list[Finding]:
    try:
        old, new = JsonStorage(base), JsonStorage(candidate)
        before, after = old.snapshot(), new.snapshot()
        # No branch-controlled flags can disable the reviewed transition check.
        history, added = journal_extension(old, new)
        verify_classification(old, new)
        if before == after:
            if added:
                raise ServiceError("governance.history", "Model history was added without a reviewed model transition.")
            return []
        current = digest(before)
        destination = digest(after)
        seen = set()
        chain = []
        receipts = []
        for path in sorted(new.path(".scl/receipts").glob("*.json")):
            relative = path.relative_to(new.root).as_posix()
            data = new.path(relative).read_bytes()
            if len(data) > 4_000_000:
                raise ServiceError("governance.receipt", "Receipt exceeds size limit.")
            receipts.append(json.loads(data))
        while current != destination:
            choices = [r for r in receipts if r.get("payload", {}).get("base_revision") == current]
            if len(choices) != 1 or current in seen:
                return [Finding("governance.unsigned", "Canonical/configuration/evidence/generated changes lack one continuous reviewed transition from the protected base. Rebase, review and commit through the service.")]
            seen.add(current)
            receipt = choices[0]
            payload = receipt["payload"]
            if payload.get("protocol") != "scl-iomr-v1" or digest(payload["before"]) != current or digest(payload["after"]) != payload.get("candidate_revision"):
                raise ServiceError("governance.receipt", "Receipt revisions do not match their reviewed file maps.")
            verifier.verify(payload, receipt["approval"])
            # Preserve and verify the coherent proposal itself, not only a marker.
            proposal = new.read_proposal(payload["proposal_id"])
            unsigned = {k: v for k, v in proposal.items() if k not in {"state", "approval", "committed_revision"}}
            if digest(unsigned) != payload["proposal_digest"] or proposal.get("state") != "committed":
                raise ServiceError("governance.proposal", "Committed proposal does not match the reviewed proposal.")
            chain.append((proposal, receipt))
            current = payload["candidate_revision"]
        if len(added) != len(chain):
            raise ServiceError("governance.history", "Every reviewed model transition requires one journal entry.")
        replay_findings = replay_chain(old, new, chain, history, added)
        if replay_findings:
            return replay_findings
        loaded = new.load()
        return candidate_findings(loaded) + generated_findings(candidate, loaded)
    except ServiceError as exc:
        return exc.findings
    except (OSError, ValueError, KeyError, TypeError, AttributeError, RecursionError) as exc:
        return [Finding("governance.invalid", f"Cannot verify the candidate: {exc}")]


def journal_extension(old: JsonStorage, new: JsonStorage, subdirectory=None) -> tuple[list[dict], list[dict]]:
    journals = [Journal(storage, subdirectory) for storage in (old, new)]
    # Check managed directories and matching files before Journal reads them.
    for journal in journals:
        directory = journal.storage.path(journal.relative)
        if directory.is_dir():
            for path in directory.glob("*.jsonl"):
                journal.storage.path(path.relative_to(journal.storage.root).as_posix())
                if not path.is_file():
                    raise ServiceError("governance.history", "A journal segment is not a regular file.")
    original, proposed = (journal.entries() for journal in journals)
    for journal, entries in zip(journals, (original, proposed)):
        problems = verify(entries, CLASSIFICATION_FORMAT) if subdirectory else verify(entries)
        if problems:
            raise ServiceError("governance.history", problems[0])
        # Journal readers infer the append position from the segment filename.
        # Validate it here, including the last partially filled segment.
        expected = [f"{seq:06d}.jsonl" for seq in range(1, len(entries) + 1, SEGMENT_ENTRIES)]
        present = [path.name for path in journal.segments()]
        counts = [len(path.read_text(encoding="utf-8").splitlines()) for path in journal.segments()]
        if expected != present or (counts and counts !=
                                  [SEGMENT_ENTRIES] * (len(counts) - 1) + [len(entries) - SEGMENT_ENTRIES * (len(counts) - 1)]):
            raise ServiceError("governance.history", "Journal segments do not match the recorded sequence.")
    if digest(proposed[:len(original)]) != digest(original):
        raise ServiceError("governance.history", "Previously recorded history was rewritten or truncated.")
    return original, proposed[len(original):]


def _entry_time(entry):
    moment = parse_time(entry["recorded_at"])
    return moment - timedelta(microseconds=1) if entry.get("clock_held") else moment


def _classification_file(storage):
    from scl.foundations import classification_digest, classification_relative

    relative = classification_relative(storage.root, storage.config, storage.model_location)
    source = storage.path(relative)
    content = source.read_bytes() if source.is_file() else None
    return relative, classification_digest(content)


def verify_classification(old, new):
    from scl.foundations import classification_digest, classification_findings

    before, additions = journal_extension(old, new, "classification")
    original_path, current_revision = _classification_file(old)
    path, destination = _classification_file(new)
    if not additions and original_path == path and current_revision == destination:
        return
    if not additions or original_path != path:
        raise ServiceError("governance.history", "Classification changes require an appended service entry at the configured path.")
    last = before[-1] if before else None
    for count, entry in enumerate(additions, len(before)):
        document = entry["document"]
        if not isinstance(document, dict):
            raise ServiceError("governance.history", "Invalid recorded classification document.")
        payload = (json.dumps(document, indent=2, sort_keys=True, ensure_ascii=False) + "\n").encode()
        revision = classification_digest(payload)
        expected = classification_entry(path, document, revision, count, last, _entry_time(entry), current_revision)
        if digest(expected) != digest(entry):
            raise ServiceError("governance.history", "Classification entry does not match the recorded document or its predecessor.")
        last, current_revision = entry, revision
    if current_revision != destination or classification_findings(last["document"], new.load()):
        raise ServiceError("governance.history", "The final recorded classification does not match a valid candidate file.")


def replay_chain(old: JsonStorage, new: JsonStorage, chain, history: list[dict], additions: list[dict]) -> list[Finding]:
    """Reproduce reviewed changes with trusted domain code in a fresh data-only tree."""
    with tempfile.TemporaryDirectory(prefix="scl-replay-") as directory:
        root = Path(directory)
        # Only model inputs/outputs are copied. Never import candidate code or
        # copy its .scl journal, .git configuration, hooks or executable tooling.
        for name in old.protected_paths():
            path = old.path(name)
            if path.is_file():
                target = root / name
                target.parent.mkdir(parents=True, exist_ok=True)
                target.write_bytes(path.read_bytes())
        for (proposal, receipt), entry in zip(chain, additions):
            store = JsonStorage(root)
            payload = receipt["payload"]
            for change in proposal["changes"]:
                if change["op"] == "declare_source":
                    source = change["source"]
                    target = store.source_path(source)
                    supplied = new.source_path(source)
                    target.parent.mkdir(parents=True, exist_ok=True)
                    target.write_bytes(supplied.read_bytes())
            with store.locked():
                if store.snapshot() != payload["before"]:
                    return [Finding("governance.replay", "Proposal inputs differ from the reviewed base.")]
                before = store.load()
                candidate, _impact = apply_changes(before, proposal, payload["reviewer"])
                findings = candidate_findings(candidate)
                if findings:
                    return findings
                writes = store.candidate_files(candidate)
                if store.after_snapshot(writes) != payload["after"]:
                    return [Finding("governance.replay", "Reviewed operations do not reproduce the model and documents. Use the trusted service version and obtain fresh review.")]
                captures = {path: text.encode() for path, text in candidate.captures.items()}
                tail_length = len(history) % SEGMENT_ENTRIES
                expected = build_entry(before, candidate, proposal, payload["reviewer"], payload,
                                       len(history), history[-1] if history else None, _entry_time(entry),
                                       captures, history[-tail_length:] if tail_length else [])
                if digest(entry) != digest(expected) or (history and entry["prior_state_digest"] != history[-1]["state_digest"]):
                    return [Finding("governance.history", "A journal entry did not reproduce the reviewed transition and history.")]
                history.append(entry)
                store.transaction(writes)
    return []


def main(argv=None):
    parser = argparse.ArgumentParser()
    parser.add_argument("--base", type=Path, required=True)
    parser.add_argument("--candidate", type=Path, required=True)
    parser.add_argument("--allowed-signers", type=Path)
    args = parser.parse_args(argv)
    signers = args.allowed_signers.resolve() if args.allowed_signers else None
    if signers is not None and any(signers.is_relative_to(tree.resolve()) for tree in (args.base, args.candidate)):
        findings = [Finding("approval.trust", "Allowed signers must be administered outside the base and candidate trees.")]
    else:
        findings = verify_transition(args.base, args.candidate, ReviewerApproval(signers))
    print(json.dumps(result(findings=findings), indent=2))
    return int(bool(findings))


if __name__ == "__main__":
    raise SystemExit(main())
