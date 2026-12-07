"""Recorded chronology of committed understanding.

The canonical JSON files stay the current state and the fast read path. Every
commit also appends one entry to an append-only journal in
`{model}/history/`, written in the same recoverable transaction as the
canonical files. For each record, relationship, source, question or
metamodel the commit changed, an entry keeps a reverse delta that turns the
new state back into the previous one, and the digest of the new state. It
does not copy the whole model, and an appended list (such as provenance) is
undone by truncation, so repeated edits do not copy their growing history.

An earlier state is reconstructed from the current state by undoing later
entries, newest first, and is accepted only when the result reproduces the
state digest recorded for that point. Nothing here consults Git.

Time is the recorded UTC commit time. Order is the transaction sequence, so
two commits with the same timestamp still have one order. A cutoff before the
first entry, or across a change the journal did not record, is unavailable;
it never falls back to the current state.
"""
from __future__ import annotations

from copy import deepcopy
from datetime import date, datetime, time, timedelta, timezone as dt_timezone
import hashlib
import json
import re
from pathlib import Path

from scl.contracts import ServiceError

FORMAT = "scl-chronology-v1"
CLASSIFICATION_FORMAT = "scl-classification-history-v1"
SEGMENT_ENTRIES = 256
KINDS = ("records", "relationships", "sources", "questions", "metamodel")
_SEGMENT = re.compile(r"(\d{6})\.jsonl")
_DATE = re.compile(r"\d{4}-\d{2}-\d{2}")


def _canonical(value) -> bytes:
    return json.dumps(value, sort_keys=True, separators=(",", ":"), ensure_ascii=False).encode()


def _digest(value) -> str:
    return hashlib.sha256(_canonical(value)).hexdigest()


def format_time(moment: datetime) -> str:
    return moment.astimezone(dt_timezone.utc).strftime("%Y-%m-%dT%H:%M:%S.%fZ")


def parse_time(text: str) -> datetime:
    return datetime.strptime(text, "%Y-%m-%dT%H:%M:%S.%fZ").replace(tzinfo=dt_timezone.utc)


def semantic_state(loaded) -> dict:
    """The recorded meaning: records, relationships, sources, questions, metamodel."""
    return {
        "records": {node["id"]: node for node in loaded.nodes if isinstance(node, dict) and isinstance(node.get("id"), str)},
        "relationships": {rel["id"]: rel for rel in loaded.relationships if isinstance(rel, dict) and isinstance(rel.get("id"), str)},
        "sources": {src["alias"]: src for src in loaded.sources if isinstance(src, dict) and isinstance(src.get("alias"), str)},
        "questions": {q["ID"]: q for q in loaded.questions if isinstance(q, dict) and isinstance(q.get("ID"), str)},
        "metamodel": {"current": loaded.metamodel} if isinstance(loaded.metamodel, dict) else {},
    }


def state_digest(state: dict) -> str:
    return _digest(state)


def reverse_delta(after, before):
    """The smallest description that turns `after` back into `before`."""
    if isinstance(after, dict) and isinstance(before, dict):
        changed = {key: reverse_delta(after[key], before[key]) for key in sorted(before)
                   if key in after and after[key] != before[key]}
        changed.update({key: {"=": deepcopy(before[key])} for key in sorted(before) if key not in after})
        delta = {}
        if changed:
            delta["keys"] = changed
        dropped = sorted(key for key in after if key not in before)
        if dropped:
            delta["drop"] = dropped
        return delta
    if isinstance(after, list) and isinstance(before, list) and len(before) <= len(after) and after[:len(before)] == before:
        return {"truncate": len(before)}
    return {"=": deepcopy(before)}


def apply_delta(value, delta):
    """Undo in place. The caller owns `value`; delta values are not copied,
    because each read parses the journal afresh and never writes it back."""
    if "=" in delta:
        return delta["="]
    if "truncate" in delta:
        del value[delta["truncate"]:]
        return value
    for key in delta.get("drop", []):
        value.pop(key, None)
    for key, inner in delta.get("keys", {}).items():
        value[key] = apply_delta(value.get(key), inner)
    return value


def interpretation(metamodel) -> dict:
    metamodel = metamodel if isinstance(metamodel, dict) else {}
    return {"name": metamodel.get("name"), "version": metamodel.get("version"), "digest": _digest(metamodel)}


class Journal:
    """Segmented append-only JSON lines under `{model}/history/`."""

    def __init__(self, storage, subdirectory: str | None = None):
        self.storage = storage
        self.directory = storage.model / "history" if subdirectory is None else storage.model / "history" / subdirectory

    @property
    def relative(self) -> str:
        return self.directory.relative_to(self.storage.root).as_posix()

    def segments(self) -> list[Path]:
        if not self.directory.is_dir() or self.directory.is_symlink():
            return []
        return sorted(p for p in self.directory.iterdir() if _SEGMENT.fullmatch(p.name) and p.is_file() and not p.is_symlink())

    def entries(self) -> list[dict]:
        entries = []
        for path in self.segments():
            for number, line in enumerate(path.read_text(encoding="utf-8").splitlines(), 1):
                if not line.strip():
                    continue
                try:
                    entry = json.loads(line)
                except json.JSONDecodeError as exc:
                    raise ServiceError("history.integrity", f"Journal line {number} of {path.name} is not JSON.") from exc
                entries.append(entry)
        return entries

    def tail(self) -> tuple[int, list[str]]:
        """Entry count and the raw lines of the last segment. A commit needs
        no more, so its cost does not grow with the length of history."""
        segments = self.segments()
        if not segments:
            return 0, []
        lines = [line for line in segments[-1].read_text(encoding="utf-8").splitlines() if line.strip()]
        start = int(_SEGMENT.fullmatch(segments[-1].name).group(1))
        return start - 1 + len(lines), lines

    def append_writes(self, entry: dict, tail_lines: list[str]) -> dict[str, bytes]:
        """Writes for one appended entry: only the last segment is rewritten."""
        index = (entry["seq"] - 1) // SEGMENT_ENTRIES
        name = f"{self.relative}/{index * SEGMENT_ENTRIES + 1:06d}.jsonl"
        lines = list(tail_lines) if (entry["seq"] - 1) % SEGMENT_ENTRIES else []
        lines.append(_canonical(entry).decode())
        return {name: ("\n".join(lines) + "\n").encode()}


def verify(entries: list[dict], expected_format: str = FORMAT) -> list[str]:
    """Chain problems: sequence, order of time, links between entries."""
    problems = []
    previous = None
    for position, entry in enumerate(entries, 1):
        if not isinstance(entry, dict) or entry.get("format") != expected_format:
            problems.append(f"entry {position} has an unknown format")
            break
        if type(entry.get("seq")) is not int or entry["seq"] != position:
            problems.append(f"entry {position} has sequence {entry.get('seq')}")
            break
        if entry.get("previous") != (_digest(previous) if previous else None):
            problems.append(f"entry {position} does not link to entry {position - 1}")
            break
        try:
            moment = parse_time(entry["recorded_at"])
        except (KeyError, TypeError, ValueError):
            problems.append(f"entry {position} has no valid recorded_at")
            break
        if previous and moment < parse_time(previous["recorded_at"]):
            problems.append(f"entry {position} is recorded before entry {position - 1}")
            break
        if expected_format == FORMAT:
            changes = entry.get("changes")
            if (not isinstance(changes, list)
                    or any(not isinstance(change, dict) or change.get("kind") not in KINDS
                           or not isinstance(change.get("id"), str) or "undo" not in change
                           or "after_digest" not in change for change in changes)
                    or any(not isinstance(entry.get(key), str) for key in (
                        "prior_state_digest", "state_digest", "committed_revision", "proposal_id"))):
                problems.append(f"entry {position} has invalid model history metadata")
                break
        previous = entry
    return problems


def gaps(entries: list[dict]) -> list[int]:
    """Transactions followed by an unrecorded change: the next entry's prior
    state is not the state this one recorded."""
    return [entry["seq"] - 1 for entry in entries[1:] if entry["prior_state_digest"] != entries[entry["seq"] - 2]["state_digest"]]


def source_digests(loaded) -> dict[str, str | None]:
    """SHA-256 of each declared source's bytes as the model sees them now."""
    from scl.foundations import _file_digest

    found = {}
    for source in loaded.sources:
        if isinstance(source, dict) and isinstance(source.get("alias"), str):
            path = source.get("path")
            found[source["alias"]] = _file_digest(loaded.root, path, loaded.captures) if isinstance(path, str) else None
    return dict(sorted(found.items()))


def effective_digests(entries: list[dict], seq: int) -> dict | None:
    """Source digests in force at a transaction: the nearest entry at or before it that recorded them."""
    for entry in reversed(entries[:seq]):
        if "source_digests" in entry:
            return entry["source_digests"]
    return None


def build_entry(before, candidate, proposal: dict, reviewer: str, payload: dict, count: int, last: dict | None,
                now: datetime, captures: dict[str, bytes] | None = None, tail: list[dict] | None = None) -> dict:
    old, new = semantic_state(before), semantic_state(candidate)
    changes = []
    for kind in KINDS:
        for key in sorted(set(old[kind]) | set(new[kind])):
            was, now_value = old[kind].get(key), new[kind].get(key)
            if was != now_value:
                # undo None: the item did not exist before this transaction.
                undo = None if was is None else {"=": deepcopy(was)} if now_value is None else reverse_delta(now_value, was)
                change = {"kind": kind, "id": key, "undo": undo,
                          "after_digest": _digest(now_value) if now_value is not None else None}
                if kind == "records" and key in candidate.authoring:
                    change["authoring"] = candidate.authoring[key]
                changes.append(change)
    recorded = now.astimezone(dt_timezone.utc)
    held = False
    if last and recorded < parse_time(last["recorded_at"]):
        # The clock went backwards. Keep order; say the time was held.
        recorded, held = parse_time(last["recorded_at"]), True
    entry = {
        "format": FORMAT,
        "seq": count + 1,
        "recorded_at": format_time(recorded),
        "previous": _digest(last) if last else None,
        "proposal_id": proposal["id"],
        "title": proposal.get("title"),
        "origin": proposal.get("origin"),
        "author": proposal.get("author"),
        "reviewer": reviewer,
        "base_revision": payload["base_revision"],
        "committed_revision": payload["candidate_revision"],
        "interpretation": interpretation(candidate.metamodel),
        "prior_state_digest": state_digest(old),
        "state_digest": state_digest(new),
        "changes": changes,
    }
    if held:
        entry["clock_held"] = True
    # Source bytes are recorded only when their digests change, and at the
    # start of each segment, so a lookup never leaves one segment.
    digests = source_digests(candidate)
    starts_segment = count % SEGMENT_ENTRIES == 0
    if starts_segment or digests != effective_digests(tail or [], len(tail or [])):
        entry["source_digests"] = digests
    if captures:
        entry["captures"] = {path: hashlib.sha256(data).hexdigest() for path, data in sorted(captures.items())}
    return entry


def parse_cutoff(as_of, timezone: str = "UTC") -> dict:
    """An inclusive UTC bound. A date means the end of that local date."""
    from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

    if not isinstance(as_of, str) or not as_of.strip():
        raise ServiceError("history.cutoff", "as_of must be a date (YYYY-MM-DD) or an ISO 8601 date and time.")
    if not isinstance(timezone, str):
        raise ServiceError("history.cutoff", "timezone must be an IANA zone name such as UTC or Europe/London.")
    try:
        zone = ZoneInfo(timezone)
    except (ZoneInfoNotFoundError, ValueError) as exc:
        raise ServiceError("history.cutoff", f"Unknown timezone {timezone!r}.") from exc
    text = as_of.strip()
    try:
        if _DATE.fullmatch(text):
            day = date.fromisoformat(text)
            end = datetime.combine(day + timedelta(days=1), time(0), tzinfo=zone) - timedelta(microseconds=1)
            return {"requested": text, "timezone": timezone, "kind": "date", "bound": end.astimezone(dt_timezone.utc)}
        moment = datetime.fromisoformat(text.replace("Z", "+00:00") if text.endswith("Z") else text)
    except ValueError as exc:
        raise ServiceError("history.cutoff", f"Cannot read as_of {as_of!r} as a date or date and time.") from exc
    explicit = moment.tzinfo is not None
    if not explicit:
        moment = moment.replace(tzinfo=zone)
    return {"requested": text, "timezone": None if explicit else timezone, "kind": "instant",
            "bound": moment.astimezone(dt_timezone.utc)}


def reconstruct(current: dict, entries: list[dict], cutoff: dict, now: datetime) -> dict:
    """The state recorded at a cutoff, or an explicit unavailable result."""
    bound = cutoff["bound"]
    meta = {"requested": cutoff["requested"], "timezone": cutoff["timezone"], "kind": cutoff["kind"],
            "bound": format_time(bound), "stable": bound < now.astimezone(dt_timezone.utc)}
    if not entries:
        return {"status": "unavailable", "cutoff": meta,
                "message": "No chronology is recorded for this model yet. Its earlier meaning is unavailable."}
    problems = verify(entries)
    if problems:
        return {"status": "unavailable", "cutoff": meta, "message": "The journal does not verify: " + problems[0] + "."}
    if state_digest(current) != entries[-1]["state_digest"]:
        return {"status": "unavailable", "cutoff": meta,
                "message": "The current model differs from the last recorded state. A change was made outside the service, so history cannot be reconstructed from it."}
    target = None
    for entry in entries:
        if parse_time(entry["recorded_at"]) <= bound:
            target = entry
        else:
            break
    if target is None:
        return {"status": "unavailable", "cutoff": meta,
                "message": f"Recorded chronology begins at {entries[0]['recorded_at']}. Nothing earlier was recorded."}
    later = [gap for gap in gaps(entries) if gap >= target["seq"]]
    if later:
        return {"status": "unavailable", "cutoff": meta,
                "message": f"An unrecorded change follows transaction {later[0]}. History at this cutoff is unavailable."}
    state = _undo(current, entries[target["seq"]:])
    if state_digest(state) != target["state_digest"]:
        return {"status": "unavailable", "cutoff": meta,
                "message": f"Undoing later transactions did not reproduce the state recorded at transaction {target['seq']}."}
    meta.update(mode="as_of", transaction=target["seq"], recorded_at=target["recorded_at"],
                committed_revision=target["committed_revision"], interpretation=target["interpretation"])
    meta["source_digests"] = effective_digests(entries, target["seq"])
    return {"status": "resolved", "cutoff": meta, "state": state}


def current_time(entries: list[dict], revision: str | None) -> dict:
    """Time identity of a current read: the last recorded transaction, if any."""
    meta = {"mode": "current", "committed_revision": revision, "transaction": None, "recorded_at": None,
            "source_digests": None}
    if entries:
        meta.update(transaction=entries[-1]["seq"], recorded_at=entries[-1]["recorded_at"])
    return meta


def loaded_at(current, state: dict):
    """A Loaded for a reconstructed state, so every reader uses one shape."""
    from dataclasses import replace

    metamodel = state["metamodel"].get("current")
    return replace(current, nodes=[state["records"][key] for key in sorted(state["records"])],
                   relationships=[state["relationships"][key] for key in sorted(state["relationships"])],
                   sources=[state["sources"][key] for key in sorted(state["sources"])],
                   questions=[state["questions"][key] for key in sorted(state["questions"])],
                   metamodel=metamodel, captures={}, questions_changed=False, authoring={})


def _undo(state: dict, later: list[dict]) -> dict:
    state = deepcopy(state)
    for entry in reversed(later):
        for change in entry["changes"]:
            bucket = state[change["kind"]]
            if change["undo"] is None:
                bucket.pop(change["id"], None)
            else:
                bucket[change["id"]] = apply_delta(bucket.get(change["id"]), change["undo"])
    return state


def classification_entry(relative: str, document: dict, digest: str, count: int, last: dict | None, now: datetime,
                         prior_revision: str | None = None) -> dict:
    """One recorded consumer classification. The document is small, so it is kept whole."""
    recorded = now.astimezone(dt_timezone.utc)
    held = bool(last and recorded < parse_time(last["recorded_at"]))
    if held:
        recorded = parse_time(last["recorded_at"])
    entry = {"format": CLASSIFICATION_FORMAT, "seq": count + 1, "recorded_at": format_time(recorded),
             "previous": _digest(last) if last else None, "path": relative, "revision": digest,
             "prior_revision": prior_revision, "document": document}
    if held:
        entry["clock_held"] = True
    return entry


def classification_at(entries: list[dict], current_revision: str, cutoff: dict) -> dict:
    """The consumer classification recorded at a cutoff, or why it is unavailable.

    Before the first recorded write it is unavailable. If the current file is
    not the last recorded one, it was changed outside the service at an
    unknown time, so cutoffs from that last write onward are unavailable.
    """
    bound = cutoff["bound"]
    if not entries:
        return {"status": "unavailable", "message": "No classification history is recorded."}
    problems = verify(entries, CLASSIFICATION_FORMAT)
    if problems:
        return {"status": "unavailable", "message": "The classification journal does not verify: " + problems[0] + "."}
    chosen = None
    for entry in entries:
        if parse_time(entry["recorded_at"]) <= bound:
            chosen = entry
        else:
            break
    if chosen is None:
        return {"status": "unavailable",
                "message": f"Classification history begins at {entries[0]['recorded_at']}. Nothing earlier was recorded."}
    following = entries[chosen["seq"]] if chosen["seq"] < len(entries) else None
    if following is None and current_revision != chosen["revision"]:
        return {"status": "unavailable",
                "message": "The classification file was changed outside the service after its last recorded write, at an unknown time."}
    if following is not None and "prior_revision" in following and following["prior_revision"] != chosen["revision"]:
        # A later recorded write found a different file than this one left:
        # something changed it in between, at an unknown time (#69).
        return {"status": "unavailable",
                "message": f"The classification file was changed outside the service between recorded writes {chosen['seq']} and {following['seq']}, at an unknown time."}
    return {"status": "resolved", "document": chosen["document"], "revision": chosen["revision"],
            "transaction": chosen["seq"], "recorded_at": chosen["recorded_at"]}


def summary(entry: dict) -> dict:
    changes = [{"kind": c["kind"], "id": c["id"],
                "change": "added" if c["undo"] is None else "removed" if c["after_digest"] is None else "changed"}
               for c in entry["changes"]]
    data = {key: entry.get(key) for key in ("seq", "recorded_at", "proposal_id", "title", "origin", "author", "reviewer",
                                             "committed_revision", "interpretation")}
    data["changes"] = changes
    if entry.get("clock_held"):
        data["clock_held"] = True
    return data


def record_authoring(entries: list[dict], record: dict | None, record_id: str) -> tuple[dict, list[dict]]:
    """Return recorded events by sequence plus any provenance preceding the journal."""
    events = {}
    state = deepcopy(record)
    for entry in reversed(entries):
        for change in entry["changes"]:
            if change["kind"] != "records" or change["id"] != record_id:
                continue
            if change["after_digest"] != (_digest(state) if state is not None else None):
                return events, []
            after = (state or {}).get("metadata", {}).get("provenance", [])
            # Copy before reverse truncation mutates the list.
            after = list(after)
            state = apply_delta(state, change["undo"]) if change["undo"] is not None else None
            before = (state or {}).get("metadata", {}).get("provenance", [])
            events[entry["seq"]] = change.get("authoring", after[len(before):])
            break
    return events, (state or {}).get("metadata", {}).get("provenance", [])
