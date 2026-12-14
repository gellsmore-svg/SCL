"""The single application boundary used by CLI, MCP and future transports."""
from __future__ import annotations

from copy import deepcopy
import json
from pathlib import Path

from scl.approval import verifier_from_environment
from scl.contracts import ServiceError, result
from scl.domain import (
    MAX_CAPTURE_BYTES,
    apply_changes,
    candidate_findings,
    dependants,
    digest,
    normalize,
    relationship,
)
from scl.model import UP
from scl.skills import verify_skills
from scl.storage import JsonStorage, Storage

OPERATIONS = {
    "get_context": "Discover scoped project context, governance and operations.",
    "bootstrap_project": "Create the minimal empty SCL project in a directory with no imk.json: configuration, the shipped metamodel, empty model arrays and the question register. Writes no canonical record; refuses an existing project.",
    "get_api_schema": "Discover exact parameters for an API operation without MCP.",
    "get_metamodel": "Read record and relationship constraints.",
    "find_records": "Find reusable records, with bounded pagination. A realisation limits the result to that context. as_of searches the recorded state at that date or time.",
    "get_record": "Read a record by stable identity. as_of reads the meaning recorded at that date or time and never falls back to the current record. A revision or realisation reads the verified pin and does not fall back to the live record.",
    "get_history": "Read the recorded chronology of committed transactions, optionally for one record, relationship, source or question id.",
    "diff_history": "Compare the model, or one realisation's context, at two dates or times (to_as_of omitted means current). Reports added, removed and changed records, relationships, sources and questions.",
    "get_trace": "Read the upstream trace to Intent. A realisation keeps only records in that context. as_of reads the recorded state at that date or time.",
    "get_dependants": "Inspect records affected by a dependency change. A realisation keeps only records in that resolved context. as_of reads the recorded state at that date or time.",
    "get_model_revision": "Read the current optimistic concurrency token.",
    "propose_change": "Store a coherent change set and validate its complete candidate.",
    "update_proposal": "Replace or rebase a proposal; invalidate earlier approval.",
    "get_proposal": "Read proposal state and its content revision.",
    "preview_change": "Preview affected records and the approval payload. Sign that payload only when the host requires a detached ML-DSA signature.",
    "validate_proposal": "Validate the entire candidate graph without committing it.",
    "reject_proposal": "Close a proposal without changing canonical content.",
    "approve_change": "Record the reviewer identity for this exact candidate. A detached ML-DSA signature is required only when the host configured allowed signers.",
    "commit_change": "Integrate an approved candidate and derived documents in one recoverable transaction.",
    "add_intent": "Propose an Intent; complete lower-layer coverage in the same proposal.",
    "add_outcome": "Propose an Outcome and automatically link it to its Intent.",
    "add_model": "Propose a Model and automatically link it to its Outcome and participants.",
    "add_requirement": "Propose a Requirement and automatically link it to its Model.",
    "link_records": "Propose a legal semantic relationship between existing records.",
    "update_requirement": "Propose changes to an existing Requirement.",
    "import_slice": "Import a legacy slice as a governed proposal; never integrate directly.",
    "capture_source": "Copy a UTF-8 project file into the model and record it as a source.",
    "add_question": "Compile one open question into the single project register.",
    "update_question": "Revise one open question already in the register.",
    "list_questions": "Read the single open-question register.",
    "validate_model": "Validate a product model and its question register, without framework release checks. as_of validates the recorded model at that date or time; realisation validates one complete context.",
    "validate_scopes": "Report domain, linkage, global and whole-model validity separately.",
    "analyse_impact": "Report affected, invalid and unknown ids for an internal, contract or revision change. as_of and realisation select the time and context.",
    "plan_metamodel_migration": "Dry-run a 2.0.0 or 2.1.0 metamodel move, or plan the missing 2.1.0 semantic projection. This does not write.",
    "get_intent_coverage": "Report how each Intent is covered (direct, through subordinate Intents, both or none), uncovered leaves, declared gaps, untraced Outcomes, refinement cycles and product readiness, kept apart from structural validity. intent narrows it to one subtree; as_of reads the recorded graph; proposal_id reports an open proposal's candidate without writing.",
    "resolve_collective": "Resolve the collective intent view: the consumer's own contributes_to links, followed recursively into catalogued read-only providers, each read at the requested time through its own history. proposal_id applies the consumer's open proposal in memory, and supplier_proposals does the same for named providers. Neither is written. as_of cannot be combined with either. Reports qualified nodes with every path, edges, per-source status and time, cycles, truncation and integration findings. Never writes to any model.",
    "review_contributions": "For each consumer-owned contribution, compare the supplier Intent when the link was recorded (or since) with now: unaffected, affected (with changed fields and local dependants), retired (with successor) or unknown. Changes nothing.",
    "export_model": "Return an optional validated portable JSON export of the model, or one realisation's context, at current or a recorded date. Refuses an invalid model or incomplete context. Ordinary reads never create one; this does not write.",
    "review_projection_rebaseline": "Read exact before/after projection and pin evidence. Never authorises a transition.",
    "plan_pin_migration": "Dry-run the explicit migration of legacy pinned references: archive status, meaning compared with current, recorded dates if any, and the changes to propose. This does not write.",
    "get_classification": "Read consumer label groups and assignments. as_of reads the classification recorded at that date or time.",
    "validate_classification": "Validate label configuration and assignments without changing the model. as_of validates the recorded classification against the model at that date or time.",
    "put_classification": "Store a valid consumer classification file outside the semantic revision.",
}
READ_OPERATIONS = {"get_api_schema", "get_context", "get_metamodel", "find_records", "get_record", "get_trace",
                   "get_dependants", "get_model_revision", "get_history", "diff_history", "get_proposal", "preview_change", "validate_proposal",
                   "list_questions", "validate_model", "validate_scopes", "analyse_impact",
                   "plan_metamodel_migration", "review_projection_rebaseline", "plan_pin_migration", "export_model", "get_intent_coverage", "resolve_collective", "review_contributions", "get_classification", "validate_classification"}


def proposal_revision(proposal):
    return digest(proposal)


class ModelService:
    def __init__(self, root: Path, *, storage: Storage | None = None, approval=None, clock=None):
        from datetime import datetime, timezone

        self.storage = storage or JsonStorage(root)
        self.clock = clock or (lambda: datetime.now(timezone.utc))
        self.root = self.storage.root
        self.approval = approval if approval is not None else verifier_from_environment(self.root)
        self.revision = None

    def execute(self, operation_name: str, **params) -> dict:
        """Public JSON contract: all errors are findings, all state access is locked."""
        operation = operation_name
        try:
            if operation.startswith("scl_"):
                operation = operation[4:]
            if operation not in OPERATIONS:
                raise ServiceError("request.operation", "Unknown operation; use get_context for discovery.")
            # Capture carries the whole file inside the request. 40 MB leaves
            # room for JSON escaping of one 32 MB source.
            if len(json.dumps(params)) > 40_000_000:
                raise ServiceError("request.size", "Request exceeds 40 MB; split it into coherent proposals.")
            with self.storage.locked(readonly=operation in READ_OPERATIONS):
                # Do not bypass an existing project's significant-operation skill gates.
                if (self.root / "meta/required-skills.md").exists() or (self.root / "validate-framework.py").is_file():
                    findings, halt = verify_skills(self.root)
                    if findings or halt:
                        return result(findings=findings)
                self.revision = digest(self.storage.snapshot())
                data = getattr(self, "_" + operation)(**params)
                return result(data, revision=self.revision)
        except ServiceError as exc:
            return result(revision=self.revision, findings=exc.findings, retryable=exc.retryable)
        except (KeyError, TypeError, ValueError, AttributeError, RecursionError) as exc:
            return result(revision=self.revision, findings=[self._finding("request.shape", f"Invalid request or stored model shape: {exc}. Query get_api_schema with this operation name and correct the indicated fields.")])
        except OSError as exc:
            return result(revision=self.revision, findings=[self._finding("storage.failure", f"Storage operation failed ({type(exc).__name__}); retry after checking permissions and recovery.")], retryable=True)

    @staticmethod
    def _finding(rule, message):
        from scl.findings import Finding
        return Finding(rule, message)

    def _check_revision(self, expected_revision):
        if expected_revision != self.revision:
            raise ServiceError("revision.conflict", "Model changed. Read current context, then update_proposal against this revision and review again.", retryable=True)

    def _bootstrap_project(self, model: str = "knowledge", metamodel_version: str = "2.1.0", model_id: str | None = None):
        # Reached only when a project already exists; see execute() below.
        raise ServiceError("bootstrap.exists", "This directory already has an SCL project (imk.json); nothing was written.")

    def _get_model_revision(self):
        return {"revision": self.revision}

    def _get_context(self, query: str = "", limit: int = 10):
        loaded = self.storage.load()
        return {"projects": [{"id": n["id"], "name": n.get("name")} for n in loaded.nodes if n["type"] == "Project"],
                "model_id": loaded.model_identity,
                "model_location": self.storage.model_location, "metamodel": self._get_metamodel(),
                "related_records": self._find_records(query=query, limit=limit),
                "sources": loaded.sources, "approval_available": True,
                "signature_required": self.approval.signature_required,
                "governance": ["Commit requires approve_change with a reviewer identity.",
                               "A detached ML-DSA signature is optional. Set SCL_ALLOWED_SIGNERS outside the checkout to require one.",
                               "Validation is not approval. Inferred basis is retained in provenance and approved as derived.",
                               "No record deletion. Retirement requires supersession. Complete candidate graphs are validated.",
                               "Direct canonical editing is unsupported. Required trusted CI verifies reviewed transitions."],
                "operations": OPERATIONS, "parameter_discovery": "get_api_schema(operation)"}

    def _get_api_schema(self, operation: str):
        from scl.contracts import input_schema
        operation = operation.removeprefix("scl_")
        if operation not in OPERATIONS:
            raise ServiceError("request.operation", "Unknown operation; use get_context.")
        return {"operation": operation, "description": OPERATIONS[operation],
                "input_schema": input_schema(getattr(type(self), "_" + operation))}

    def _get_metamodel(self):
        meta = deepcopy(self.storage.load().metamodel)
        meta["record_conventions"] = {"Requirement": "metadata.acceptance", "Outcome": "metadata.measure",
                                      "Model": "interaction, involves participants, steps with from/to/message"}
        if meta.get("version") == "2.1.0":
            meta["record_conventions"].update({
                "Foundation": "shared context addressed by metadata.authority",
                "Realisation": "purpose-specific context; references a foundation by identity, no pin required; reads choose the time with as_of",
                "Domain": "organisational context, not a truth value",
                "Linkage": "metadata.endpoints and metadata.relations; domains are derived from ownership",
                "Proposition": "a claim that is not forced into the Intent to Requirement chain",
                "epistemic": "optional metadata.epistemic, orthogonal to basis, status and approval; warrants may list more than one warrant; role and applicability are free strings",
                "classification": "consumer file outside the semantic revision; labels are not authorisation",
                "provenance": "current record keeps the latest authoring event; get_history with id returns earlier recorded events",
                "context identity": "selected semantic records, relationships, interpretation and cited source digests",
                "portable export": "bounded local graph and explicit external references; embedded sources are inert UTF-8 data",
                "contributes_to": "external Intent written model_id::record_id -> local Intent; consumer-owned; read-only traversal follows refinement and dependencies under the root federation.json catalogue",
                "Intent refinement": "refines child -> parent; acyclic, multiple parents, no fixed depth; an Intent is covered by a direct Outcome, a refining Intent, or a declared gap (metadata.gaps); get_intent_coverage reports intent coverage readiness",
            })
            meta["experimental"] = "2.1.0 is an additive candidate. 2.0.0 projects remain valid. It is not a release approval."
        meta["change_operations"] = ["add_record", "update_record", "add_relationship", "remove_relationship", "retire_record", "declare_source", "capture_source", "add_question", "update_question", "migrate_metamodel", "amend_metamodel"]
        return meta

    @staticmethod
    def _page(items, offset=0, limit=20):
        if type(offset) is not int or type(limit) is not int or offset < 0 or not 1 <= limit <= 100:
            raise ServiceError("query.page", "offset must be nonnegative; limit must be between 1 and 100.")
        return {"items": items[offset:offset+limit], "total": len(items),
                "next_offset": offset+limit if offset+limit < len(items) else None}

    def _scoped_view(self, loaded, realisation: str | None, record_id: str = "", time: dict | None = None):
        from scl.foundations import context_view

        if realisation is None:
            return None
        if realisation not in loaded.by_id or loaded.by_id[realisation].get("type") != "Realisation":
            if (time or {}).get("mode") == "as_of":
                raise ServiceError("history.absent", "That realisation was not part of the recorded model at this cutoff. The current model was not returned.", record_id)
            raise ServiceError("revision.unavailable", "That realisation is not in the model. The live record was not returned.", record_id)
        view = context_view(loaded, realisation, time)
        if view is None:
            raise ServiceError("revision.unavailable", "That realisation is not in the model. The live record was not returned.", record_id)
        return view

    @staticmethod
    def _realisation_param(realisation, record_id: str = ""):
        if realisation is not None and not isinstance(realisation, str):
            raise ServiceError("request.shape", "realisation must be a string.", record_id)
        if isinstance(realisation, str) and not realisation.strip():
            return None
        return realisation

    def _resolved_view(self, loaded, realisation: str, record_id: str = "", time: dict | None = None):
        """A resolved view or a typed error. An unresolved context is never read as success."""
        view = self._scoped_view(loaded, realisation, record_id, time)
        if view["status"] != "resolved":
            raise ServiceError(view["rule"], view["message"], record_id)
        return view

    def _in_view(self, view, record_id: str):
        """The resolved body of one record, or a typed error. No stub, no live fallback."""
        if record_id in view["unavailable"]:
            raise ServiceError(
                "revision.incomplete",
                "The record is required by this context but its content is not in the pinned revision. The live record was not returned.",
                record_id,
            )
        if record_id not in view["ids"]:
            raise ServiceError("revision.context", "The record is outside this realisation context. The live record was not returned.", record_id)
        return view["bodies"][record_id]

    def _temporal(self, as_of=None, timezone="UTC"):
        """The one model state and time every read uses: current, or recorded at a cutoff."""
        from scl.chronology import Journal, loaded_at

        loaded = self.storage.load()
        if as_of is None:
            count, tail = Journal(self.storage).tail()
            last = json.loads(tail[-1]) if tail else None
            time = {"mode": "current", "committed_revision": self.revision, "transaction": None, "recorded_at": None,
                    "source_digests": None}
            if last is not None and last.get("committed_revision") == self.revision:
                time.update(transaction=count, recorded_at=last["recorded_at"])
            elif last is not None:
                # The files changed after the last recorded transaction; do not
                # attribute that unrecorded state to it (#69).
                time.update(unrecorded_changes=True, last_recorded={"transaction": count, "recorded_at": last["recorded_at"]})
            return loaded, time
        recorded = self._as_of(loaded, as_of, timezone)
        return loaded_at(loaded, recorded["state"]), recorded["cutoff"]

    @staticmethod
    def _absent(loaded, record_id, time):
        if record_id in loaded.by_id:
            return
        if time.get("mode") == "as_of":
            raise ServiceError("history.absent", "The record was not part of the recorded model at this cutoff. The current record was not returned.", record_id)
        raise ServiceError("record.missing", "No record with that id; use find_records.", record_id)

    def _as_of(self, loaded, as_of, timezone):
        from scl.chronology import Journal, parse_cutoff, reconstruct, semantic_state

        recorded = reconstruct(semantic_state(loaded), Journal(self.storage).entries(), parse_cutoff(as_of, timezone), self.clock())
        if recorded["status"] != "resolved":
            raise ServiceError("history.unavailable", recorded["message"] + " The current model was not returned.")
        return recorded

    def _get_history(self, id: str | None = None, offset: int = 0, limit: int = 20):
        from scl.chronology import Journal, gaps as history_gaps, record_authoring, semantic_state, state_digest, summary, verify

        entries = Journal(self.storage).entries()
        problems = verify(entries)
        loaded = self.storage.load()
        current = state_digest(semantic_state(loaded))
        if not problems and entries and current != entries[-1]["state_digest"]:
            problems.append("the current model differs from the last recorded state")
        chosen = [e for e in entries if id is None or any(c["id"] == id for c in e.get("changes", []))]
        gaps = [] if problems else history_gaps(entries)
        rows = [summary(entry) for entry in reversed(chosen)]
        page = self._page(rows, offset, limit)
        if id is not None and not problems:
            events, prior = record_authoring(entries, loaded.by_id.get(id), id)
            for row in page["items"]:
                if row["seq"] in events:
                    row["authoring"] = events[row["seq"]]
            page["prior_authoring"] = self._page(prior, offset, limit)
        return {"recorded": bool(entries), "begins": entries[0]["recorded_at"] if entries else None,
                "transactions": len(entries), "verified": not problems, "problems": problems, "gaps": gaps,
                "entries": page}

    def _diff_history(self, from_as_of: str, to_as_of: str | None = None, timezone: str = "UTC",
                      realisation: str | None = None, id: str | None = None, offset: int = 0, limit: int = 20):
        from scl.foundations import _public_time, view_metadata

        realisation = self._realisation_param(realisation)
        if not isinstance(from_as_of, str) or not from_as_of.strip():
            raise ServiceError("history.cutoff", "from_as_of is required: the earlier date or time.")
        sides = []
        for as_of in (from_as_of, to_as_of):
            loaded, time = self._temporal(as_of, timezone)
            if realisation is None:
                buckets = {"records": loaded.by_id,
                           "relationships": {r["id"]: r for r in loaded.relationships if isinstance(r, dict) and isinstance(r.get("id"), str)},
                           "sources": {src["alias"]: src for src in loaded.sources if isinstance(src, dict) and "alias" in src},
                           "questions": {item["ID"]: item for item in loaded.questions if isinstance(item, dict) and "ID" in item}}
                context = None
            else:
                view = self._resolved_view(loaded, realisation, time=time)
                buckets = {"records": view["bodies"],
                           "relationships": {r["id"]: r for r in view["edges"] if isinstance(r.get("id"), str)}}
                context = view_metadata(view)
            sides.append((buckets, time, context))
        (old, old_time, old_context), (new, new_time, new_context) = sides
        if old_time.get("transaction") and new_time.get("transaction") and old_time["transaction"] > new_time["transaction"]:
            raise ServiceError("history.cutoff", "from_as_of resolves after to_as_of. Give the earlier time first.")
        changes = []
        for kind in old:
            for key in sorted(set(old[kind]) | set(new[kind])):
                if id is not None and key != id:
                    continue
                before, after = old[kind].get(key), new[kind].get(key)
                if before == after:
                    continue
                change = "added" if before is None else "removed" if after is None else "changed"
                changes.append({"kind": kind, "id": key, "change": change, "before": before, "after": after})
        data = {"from": _public_time(old_time), "to": _public_time(new_time), "changes": self._page(changes, offset, limit)}
        if realisation is not None:
            data["from_context"], data["to_context"] = old_context, new_context
        return data

    def _find_records(self, query: str = "", type: str | None = None, offset: int = 0, limit: int = 20, realisation: str | None = None,
                      as_of: str | None = None, timezone: str = "UTC"):
        from scl.foundations import view_metadata

        from scl.foundations import _public_time

        realisation = self._realisation_param(realisation)
        loaded, time = self._temporal(as_of, timezone)
        context = None
        if realisation is None:
            nodes = [node for node in loaded.nodes if isinstance(node, dict)]
        else:
            view = self._resolved_view(loaded, realisation, time=time)
            nodes = [view["bodies"][record_id] for record_id in sorted(view["ids"])]
            context = view_metadata(view)
        needle = query.casefold()
        matches = [
            node for node in nodes
            if (type is None or node.get("type") == type)
            and needle in " ".join(str(node.get(key, "")) for key in ("id", "name", "description")).casefold()
        ]
        page = self._page([{key: node.get(key) for key in ("id", "type", "name", "status", "description")} for node in matches], offset, limit)
        if context is not None:
            page["context"] = context
        elif as_of is not None:
            page["as_of"] = _public_time(time)
        return page

    def _get_record(self, record_id: str, revision: str | None = None, realisation: str | None = None,
                    as_of: str | None = None, timezone: str = "UTC"):
        from scl.foundations import _public_time, pinned_record_revision, resolve_revision, view_metadata

        if as_of is not None and revision is not None:
            raise ServiceError("history.scope", "as_of selects a time and revision selects a legacy pin; use one. Nothing was read.", record_id)

        if revision is not None and not isinstance(revision, str):
            raise ServiceError("request.shape", "revision must be a string.", record_id)
        realisation = self._realisation_param(realisation, record_id)
        if isinstance(revision, str) and not revision.strip():
            revision = None
        loaded, time = self._temporal(as_of, timezone)
        if realisation is not None:
            view = self._scoped_view(loaded, realisation, record_id, time)
            if view["status"] == "invalid":
                raise ServiceError(view["rule"], view["message"], record_id)
            if view["status"] != "resolved":
                # Local records stay readable, marked incomplete. Foundation meaning is withheld.
                if record_id in view["local"] and revision is None:
                    return {"record": view["bodies"][record_id], "context": view_metadata(view)}
                if record_id in view["local"]:
                    raise ServiceError(
                        "revision.conflict",
                        "An explicit revision does not apply to a record outside foundation authority. The live record was not returned.",
                        record_id,
                    )
                raise ServiceError(view["rule"], view["message"], record_id)
            body = self._in_view(view, record_id)
            if record_id in view["records"] and view["pins"]:
                pinned = pinned_record_revision(loaded, realisation, record_id, body)
                if pinned is None:
                    raise ServiceError("revision.unavailable", "The realisation has no pin for this foundation. The live record was not returned.", record_id)
                if revision is not None and revision != pinned:
                    raise ServiceError("revision.conflict", "The realisation pin does not match the requested revision. The live record was not returned.", record_id)
                return {"record": body, "revision": pinned, "context": view_metadata(view)}
            if revision is not None:
                raise ServiceError(
                    "revision.conflict",
                    "An explicit revision does not apply to a record outside foundation authority. The live record was not returned.",
                    record_id,
                )
            return {"record": body, "context": view_metadata(view)}
        if as_of is not None:
            self._absent(loaded, record_id, time)
            return {"record": loaded.by_id[record_id], "as_of": _public_time(time)}
        if revision is not None:
            document, rule, message = resolve_revision(loaded.root, revision)
            if rule:
                raise ServiceError(rule, message or "Pinned revision was not returned.", record_id)
            records = document.get("records") if isinstance(document, dict) else None
            stored = records.get(record_id) if isinstance(records, dict) else None
            if not isinstance(stored, dict):
                raise ServiceError("revision.unavailable", "Pinned revision is not available. The live record was not returned.", record_id)
            return {"record": stored, "revision": revision, "archive": {
                "format": document.get("format") or "legacy", "dated": False,
                "note": "An archived pin snapshot. It carries no recorded time and is read only by explicit revision."}}
        if record_id not in loaded.by_id:
            raise ServiceError("record.missing", "No record with that id; use find_records.", record_id)
        node = loaded.by_id[record_id]
        if node.get("type") == "Foundation":
            from scl.foundations import current_foundation_revision
            current = current_foundation_revision(loaded, record_id)
            if current is not None:
                return {"record": node, "foundation_revision": current}
        return {"record": node}

    def _get_trace(self, record_id: str, offset: int = 0, limit: int = 50, realisation: str | None = None,
                   as_of: str | None = None, timezone: str = "UTC"):
        from scl.foundations import _public_time, view_metadata

        realisation = self._realisation_param(realisation, record_id)
        loaded, time = self._temporal(as_of, timezone)
        if realisation is None:
            self._absent(loaded, record_id, time)
            relationships, bodies, unavailable, context = loaded.relationships, loaded.by_id, set(), None
        else:
            view = self._resolved_view(loaded, realisation, record_id, time)
            self._in_view(view, record_id)
            relationships, bodies = view["edges"], view["bodies"]
            unavailable, context = set(view["unavailable"]), view_metadata(view)
        seen, pending, edges, missing = {record_id}, [record_id], [], set()
        while pending:
            current = pending.pop()
            for rel in relationships:
                if not isinstance(rel, dict) or rel.get("from") != current or rel.get("type") not in UP:
                    continue
                target = rel.get("to")
                if not isinstance(target, str):
                    continue
                if target not in bodies:
                    if target in unavailable:
                        missing.add(target)
                    continue
                edges.append(rel)
                if target not in seen:
                    pending.append(target)
                    seen.add(target)
        rows = [bodies[item] for item in sorted(seen)]
        data = {"records": self._page(rows, offset, limit), "relationships": self._page(edges, offset, limit)}
        if context is not None:
            context["unavailable"] = sorted(set(context["unavailable"]) | missing)
            context["complete"] = context["complete"] and not missing
            data["context"] = context
        elif as_of is not None:
            data["as_of"] = _public_time(time)
        return data

    def _get_dependants(self, record_id: str, offset: int = 0, limit: int = 50, realisation: str | None = None,
                        as_of: str | None = None, timezone: str = "UTC"):
        from scl.foundations import _public_time, view_metadata

        realisation = self._realisation_param(realisation, record_id)
        loaded, time = self._temporal(as_of, timezone)
        if realisation is None:
            self._absent(loaded, record_id, time)
            page = self._page(dependants(loaded, [record_id]), offset, limit)
            if as_of is not None:
                page["as_of"] = _public_time(time)
            return page
        view = self._resolved_view(loaded, realisation, record_id, time)
        self._in_view(view, record_id)
        seen, pending = {record_id}, [record_id]
        while pending:
            current = pending.pop()
            neighbours = [rel.get("from") for rel in view["edges"] if rel.get("to") == current]
            neighbours += [
                body["id"] for body in view["bodies"].values()
                if any(current in step.get("binds", []) or current in (step.get("from"), step.get("to"))
                       for step in body.get("steps", []) if isinstance(step, dict))
            ]
            for item in neighbours:
                if isinstance(item, str) and item in view["ids"] and item not in seen:
                    seen.add(item)
                    pending.append(item)
        page = self._page(sorted(seen - {record_id}), offset, limit)
        page["context"] = view_metadata(view)
        return page

    def _save(self, proposal):
        self.storage.save_proposal(proposal)

    def _get_proposal(self, proposal_id: str):
        proposal = self.storage.read_proposal(proposal_id)
        return {"proposal": proposal, "proposal_id": proposal_id, "proposal_revision": proposal_revision(proposal)}

    def _propose_change(self, title: str, changes: list[dict], expected_revision: str,
                        origin: str = "ai-inferred", author: str = "agent"):
        self._check_revision(expected_revision)
        if not isinstance(title, str) or not title.strip() or not isinstance(author, str) or not author.strip():
            raise ServiceError("proposal.identity", "Supply a non-empty title and author claim.")
        proposal = {"title": title, "changes": normalize(changes, origin), "base_revision": self.revision,
                    "origin": origin, "author": author, "state": "proposed"}
        proposal["id"] = "proposal-" + digest(proposal)[:24]
        if self.storage.proposal_exists(proposal["id"]):
            existing = self.storage.read_proposal(proposal["id"])
            # Identical retries share the id. A different body, or a closed
            # proposal, must not be returned as if it were this request.
            same = (
                existing.get("title") == proposal["title"]
                and existing.get("origin") == proposal["origin"]
                and existing.get("author") == proposal["author"]
                and existing.get("changes") == proposal["changes"]
            )
            if same and existing.get("state") in {"proposed", "approved"}:
                proposal = existing
            else:
                raise ServiceError(
                    "proposal.conflict",
                    "Stored proposal content differs or the proposal is closed.",
                )
        else:
            self._save(proposal)
        return self._proposal_report(proposal)

    def _update_proposal(self, proposal_id: str, changes: list[dict], expected_revision: str,
                         expected_proposal_revision: str):
        self._check_revision(expected_revision)
        proposal = self.storage.read_proposal(proposal_id)
        self._editable(proposal, expected_proposal_revision)
        proposal.update(changes=normalize(changes, proposal["origin"]), base_revision=self.revision, state="proposed")
        proposal.pop("approval", None)
        self._save(proposal)
        return self._proposal_report(proposal)

    @staticmethod
    def _editable(proposal, expected_proposal_revision):
        if proposal_revision(proposal) != expected_proposal_revision:
            raise ServiceError("proposal.conflict", "Proposal changed; read it and retry with its current proposal_revision.", retryable=True)
        if proposal["state"] in {"committed", "rejected"}:
            raise ServiceError("proposal.state", "Closed proposals cannot be changed; propose a new change set.")

    def _evaluate(self, proposal, reviewer="pending-review"):
        self._check_revision(proposal["base_revision"])
        candidate, impact = apply_changes(self.storage.load(), proposal, reviewer)
        findings = candidate_findings(candidate)
        # Framework-specific gates remain opt-in for consumers, automatic for SCL.
        if (self.root / "validate-framework.py").is_file():
            from scl.framework import framework_findings
            from scl.gates import behavior_findings
            findings += framework_findings(self.root) + behavior_findings(self.root, candidate)
        if findings:
            return candidate, impact, findings, {}, None
        # No foundation snapshots are written: history is the journal (#69).
        writes = self.storage.candidate_files(candidate)
        before = self.storage.snapshot()
        after = self.storage.after_snapshot(writes)
        payload = {"protocol": "scl-iomr-v1", "proposal_id": proposal["id"],
                   "proposal_digest": digest({k: v for k, v in proposal.items() if k not in {"state", "approval", "committed_revision"}}),
                   "reviewer": reviewer, "before": before, "after": after,
                   "base_revision": digest(before), "candidate_revision": digest(after)}
        return candidate, impact, [], writes, payload

    def _proposal_report(self, proposal, reviewer="pending-review", offset=0, limit=20):
        from dataclasses import asdict
        data = {"proposal_id": proposal["id"], "proposal_revision": proposal_revision(proposal),
                "state": proposal["state"],
                "required_approvals": ["detached-signature"] if self.approval.signature_required else ["reviewer"],
                "approval_verified": False, "validation_status": "invalid",
                "changes": proposal.get("changes", [])}
        try:
            candidate, impact, findings, writes, payload = self._evaluate(proposal, reviewer)
            data.update(impact)
            data["dependants"] = self._page(impact["dependants"], offset, limit)
            data["validation_findings"] = [asdict(f) for f in findings]
            data["validation_status"] = "valid" if not findings else "invalid"
            data["records"] = self._page([n for n in candidate.nodes if n["id"] in impact["affected_records"]], offset, limit)
            data["relationship_ids"] = self._page([r["id"] for r in candidate.relationships if r["from"] in impact["affected_records"] or r["to"] in impact["affected_records"]], offset, limit)
            data["generated_files"] = [p for p in writes if p.endswith(".md")]
            data["approval_payload"] = payload
            if findings:
                data["recommended_actions"] = ["Correct findings with update_proposal."]
            elif self.approval.signature_required:
                data["recommended_actions"] = ["Sign approval_payload with ML-DSA, then call approve_change with the reviewer identity, the signature, and commit_change."]
            else:
                data["recommended_actions"] = ["Call approve_change with the reviewer identity, then commit_change."]
        except ServiceError as exc:
            data["validation_findings"] = [asdict(f) for f in exc.findings]
            data["retryable"] = exc.retryable
            data["recommended_actions"] = ["Refresh context and correct/rebase with update_proposal."]
        return data

    def _preview_change(self, proposal_id: str, reviewer: str = "pending-review", offset: int = 0, limit: int = 20):
        return self._proposal_report(self.storage.read_proposal(proposal_id), reviewer, offset, limit)

    _validate_proposal = _preview_change

    def _reject_proposal(self, proposal_id: str, reason: str, expected_proposal_revision: str):
        proposal = self.storage.read_proposal(proposal_id)
        self._editable(proposal, expected_proposal_revision)
        if not reason.strip():
            raise ServiceError("proposal.reason", "Record why the proposal is being withdrawn.")
        proposal.update(state="rejected", rejection={"reason": reason, "authority": "caller-withdrawal; not a human review attestation"})
        proposal.pop("approval", None)
        self._save(proposal)
        return self._get_proposal(proposal_id)

    def _approve_change(self, proposal_id: str, identity: str, expected_revision: str, signature: str | None = None):
        self._check_revision(expected_revision)
        proposal = self.storage.read_proposal(proposal_id)
        if proposal["state"] not in {"proposed", "approved"}:
            raise ServiceError("proposal.state", "Only open proposals can be approved.")
        _, _, findings, _, payload = self._evaluate(proposal, identity)
        if findings:
            error = ServiceError("proposal.invalid", "Correct candidate validation findings before approval.")
            error.findings = findings
            raise error
        approval = {"identity": identity}
        if isinstance(signature, str) and signature.strip():
            approval["signature"] = signature
        self.approval.verify(payload, approval)
        proposal.update(state="approved", approval=approval)
        self._save(proposal)
        return {**self._get_proposal(proposal_id), "approval_verified": True}

    def _commit_change(self, proposal_id: str, expected_revision: str):
        proposal = self.storage.read_proposal(proposal_id)
        if proposal["state"] == "committed":
            receipt = self.storage.read_receipt(proposal_id)
            self.approval.verify(receipt["payload"], receipt["approval"])
            unsigned = {k: v for k, v in proposal.items() if k not in {"state", "approval", "committed_revision"}}
            if digest(unsigned) != receipt["payload"]["proposal_digest"] or proposal["committed_revision"] != receipt["payload"]["candidate_revision"]:
                raise ServiceError("approval.invalid", "Committed proposal differs from its receipt.")
            if self.storage.snapshot() != receipt["payload"]["after"]:
                raise ServiceError("revision.conflict", "Committed tree does not match the reviewed receipt.")
            return {"proposal_id": proposal_id, "state": "committed", "already_committed": True,
                    "committed_revision": proposal["committed_revision"]}
        self._check_revision(expected_revision)
        if proposal["state"] != "approved" or not proposal.get("approval"):
            raise ServiceError("approval.required", "Call approve_change with the reviewer identity before commit.", proposal_id)
        approval = proposal["approval"]
        candidate, impact, findings, writes, payload = self._evaluate(proposal, approval["identity"])
        if findings:
            error = ServiceError("proposal.invalid", "Candidate no longer validates.")
            error.findings = findings
            raise error
        self.approval.verify(payload, approval)
        # A last compare detects non-service changes during rendering. Filesystem
        # permissions/required CI are still necessary against hostile writers.
        if digest(self.storage.snapshot()) != self.revision or self.storage.after_snapshot(writes) != payload["after"]:
            raise ServiceError("revision.conflict", "Model changed during preparation; retry.", retryable=True)
        from scl.chronology import Journal, build_entry

        before = self.storage.load()
        journal = Journal(self.storage)
        count, tail = journal.tail()
        tail_entries = [json.loads(line) for line in tail]
        last = tail_entries[-1] if tail_entries else None
        captures = {path: content.encode() for path, content in candidate.captures.items()}
        entry = build_entry(before, candidate, proposal, approval["identity"], payload, count, last, self.clock(), captures,
                            tail_entries)
        proposal.update(state="committed", committed_revision=payload["candidate_revision"])
        self.storage.commit(writes, proposal, {"payload": payload, "approval": approval}, journal.append_writes(entry, tail))
        self.revision = payload["candidate_revision"]
        impact["dependants"] = self._page(impact["dependants"])
        committed = {"proposal_id": proposal_id, "state": "committed", "committed_revision": self.revision,
                     "transaction": {"seq": entry["seq"], "recorded_at": entry["recorded_at"]}, **impact}
        return committed

    def _add(self, kind, record, expected_revision, parent_id=None, participants=None, related_changes=None,
             origin="ai-inferred", author="agent"):
        record = deepcopy(record)
        record["type"] = kind
        changes = normalize([{"op": "add_record", "record": record}], origin)
        rid = changes[0]["record"]["id"]
        if kind != "Intent":
            if not parent_id:
                raise ServiceError("trace.reach-intent", "Supply parent_id to reuse the existing upstream chain.")
            reltype = {"Outcome": "delivers", "Model": "serves", "Requirement": "specifies"}[kind]
            changes.append({"op": "add_relationship", "relationship": relationship(reltype, rid, parent_id)})
        for participant in participants or []:
            changes.append({"op": "add_relationship", "relationship": relationship("involves", rid, participant)})
        changes.extend(related_changes or [])
        return self._propose_change(f"Add {kind}: {record['name']}", changes, expected_revision, origin, author)

    def _add_intent(self, record: dict, expected_revision: str, related_changes: list | None = None, origin: str = "ai-inferred", author: str = "agent"):
        return self._add("Intent", record, expected_revision, related_changes=related_changes, origin=origin, author=author)

    def _add_outcome(self, record: dict, parent_id: str, expected_revision: str, related_changes: list | None = None, origin: str = "ai-inferred", author: str = "agent"):
        return self._add("Outcome", record, expected_revision, parent_id, related_changes=related_changes, origin=origin, author=author)

    def _add_model(self, record: dict, parent_id: str, participants: list[str], expected_revision: str, related_changes: list | None = None, origin: str = "ai-inferred", author: str = "agent"):
        return self._add("Model", record, expected_revision, parent_id, participants, related_changes, origin, author)

    def _add_requirement(self, record: dict, parent_id: str, expected_revision: str, origin: str = "ai-inferred", author: str = "agent"):
        return self._add("Requirement", record, expected_revision, parent_id, origin=origin, author=author)

    def _link_records(self, type: str, source: str, target: str, rationale: str, expected_revision: str,
                      origin: str = "ai-inferred", author: str = "agent"):
        return self._propose_change("Link existing records", [{"op": "add_relationship", "relationship": relationship(type, source, target, rationale)}], expected_revision, origin, author)

    def _update_requirement(self, record_id: str, patch: dict, expected_revision: str, origin: str = "ai-inferred", author: str = "agent"):
        if self._get_record(record_id)["record"]["type"] != "Requirement":
            raise ServiceError("record.type", "update_requirement requires a Requirement id.")
        return self._propose_change("Update requirement", [{"op": "update_record", "id": record_id, "patch": patch}], expected_revision, origin, author)

    def _import_slice(self, slug: str, expected_revision: str):
        changes = self.storage.legacy_changes(slug)
        return self._propose_change("Import legacy slice " + slug, changes, expected_revision)

    def _capture_source(self, alias: str, path: str, ref: str, expected_revision: str, origin: str = "ai-inferred", author: str = "agent"):
        from scl.model import contained_path

        file_path = contained_path(self.root, path)
        if file_path is None or not file_path.is_file():
            raise ServiceError("ref.evidence", "Source must be an existing file inside the project.", alias)
        try:
            # Keep CR LF. Path.read_text would translate it and lose those bytes.
            content = file_path.read_bytes().decode("utf-8")
        except UnicodeError as exc:
            raise ServiceError("ref.evidence", "Only UTF-8 text can be captured into the model.", alias) from exc
        if len(content.encode()) > MAX_CAPTURE_BYTES:
            raise ServiceError("request.size", "Captured file exceeds 32000000 bytes, so it cannot be copied whole.", alias)
        change = {"op": "capture_source", "source": {"alias": alias, "path": path, "ref": ref}, "content": content}
        return self._propose_change(f"Capture source {alias}", [change], expected_revision, origin, author)

    def _add_question(self, question: dict, expected_revision: str, origin: str = "ai-inferred", author: str = "agent"):
        title = str(question.get("Question") or question.get("ID") or "open question")
        return self._propose_change(f"Add question: {title}", [{"op": "add_question", "question": question}], expected_revision, origin, author)

    def _update_question(self, question_id: str, patch: dict, expected_revision: str, origin: str = "ai-inferred", author: str = "agent"):
        return self._propose_change(f"Update question {question_id}", [{"op": "update_question", "id": question_id, "patch": patch}], expected_revision, origin, author)

    def _list_questions(self, offset: int = 0, limit: int = 20):
        from scl.questions import questions_path

        loaded = self.storage.load()
        return {"path": "meta/open-questions.md", "present": questions_path(self.root).is_file(),
                "questions": self._page(loaded.questions, offset, limit)}

    def _validate_model(self, scope: str | None = None, realisation: str | None = None,
                        as_of: str | None = None, timezone: str = "UTC"):
        from scl.model import metamodel_findings
        from scl.questions import question_findings
        from scl.foundations import _public_time, scope_report, view_metadata

        realisation = self._realisation_param(realisation)
        loaded, time = self._temporal(as_of, timezone)
        data = {"time": _public_time(time)}
        if realisation is not None:
            if scope not in (None, "", "model"):
                raise ServiceError("validation.scope", "Use either scope or realisation.", scope)
            view = self._resolved_view(loaded, realisation, time=time)
            if not view["complete"]:
                # Conformance is never certified for an incomplete context.
                error = ServiceError("context.incomplete", "The realisation context is incomplete at this time, so it cannot be validated as conforming.", realisation)
                from scl.findings import Finding
                error.findings = [Finding("context.incomplete", f"Unavailable in this context: {item}", realisation)
                                  for item in view["unavailable"]]
                raise error
            findings, unchecked = self._relevant_findings(loaded, time, view, realisation)
            data["context"] = view_metadata(view)
            if unchecked:
                data["not_checked_sources"] = {alias: reason for alias, reason in unchecked.items() if alias in view["sources"]}
        elif scope in (None, "", "model"):
            # The question register and metamodel files are current files; a
            # dated validation checks the recorded model only and says so.
            findings, unchecked = self._relevant_findings(loaded, time)
            if unchecked:
                data["not_checked_sources"] = unchecked
            if as_of is None:
                findings = (metamodel_findings(self.root) + findings
                            + question_findings(self.root, "project", self.storage.model_location))
            else:
                data["not_checked"] = ["metamodel files", "question register file"]
        else:
            scoped = scope_report(loaded, time)
            findings = self._scope_findings(scoped, scope)
            if scoped["scoped_sources"].get(scope):
                data["not_checked_sources"] = scoped["scoped_sources"][scope]
        if findings:
            error = ServiceError("model.invalid", "Product model or question register is not valid.")
            error.findings = findings
            raise error
        return {"validation_status": "partial" if data.get("not_checked_sources") else "valid",
                "complete": not data.get("not_checked_sources"), "scope": scope or ("realisation" if realisation else "model"),
                "records": len(loaded.nodes), "questions": len(loaded.questions), **data}

    @staticmethod
    def _relevant_findings(loaded, time, view=None, realisation=None):
        """Structural findings against the source bytes of the selected time.

        For a context, keep findings on its records, on the relationships
        inside it and model-wide findings; findings elsewhere are unrelated
        (#69). Returns (findings, sources not checked)."""
        from scl.foundations import historical_structural_findings

        findings, unchecked = historical_structural_findings(loaded, time)
        if view is not None:
            edge_ids = {rel.get("id") for rel in view["edges"]}
            edge_ids.update(rel.get("id") for rel in loaded.relationships if isinstance(rel, dict)
                            and isinstance(rel.get("from"), str) and rel["from"] in view["ids"]
                            and (not isinstance(rel.get("to"), str) or rel["to"] not in loaded.by_id))
            keep = view["ids"] | edge_ids | {realisation, ""}
            findings = [f for f in findings if f.record_id in keep]
        return findings, unchecked

    @staticmethod
    def _pack_findings(findings, unchecked=None) -> dict:
        from dataclasses import asdict
        ordered = sorted(findings, key=lambda item: (item.rule, item.record_id, item.message))
        data = {"status": "invalid" if ordered else "partial" if unchecked else "valid",
                "findings": [asdict(item) for item in ordered]}
        if unchecked:
            data["not_checked_sources"] = unchecked
        return data

    def _scope_findings(self, report, scope: str):
        kind, separator, ident = scope.partition(":")
        if separator != ":" or kind not in {"domain", "linkage"} or not ident:
            raise ServiceError("validation.scope", "Scope must be model, domain:<id> or linkage:<id>.", scope)
        bucket = report["domains"] if kind == "domain" else report["linkages"]
        if ident not in bucket:
            raise ServiceError("validation.scope", "That scope is not in the model.", ident)
        return bucket[ident]

    def _validate_scopes(self):
        from scl.foundations import linkage_surface, scope_report
        loaded = self.storage.load()
        report = scope_report(loaded)
        return {
            "domains": {key: self._pack_findings(value, report["scoped_sources"].get(f"domain:{key}"))
                        for key, value in sorted(report["domains"].items())},
            "linkages": {key: self._pack_findings(value, report["scoped_sources"].get(f"linkage:{key}"))
                         for key, value in sorted(report["linkages"].items())},
            "global": self._pack_findings(report.get("global", [])),
            "model": self._pack_findings(report["model"], report["not_checked_sources"]),
            "linkage_surface": linkage_surface(loaded),
        }

    def _analyse_impact(self, record_id: str, change_kind: str = "internal", realisation: str | None = None,
                        as_of: str | None = None, timezone: str = "UTC"):
        from scl.foundations import _public_time, analyse_impact, view_metadata

        realisation = self._realisation_param(realisation, record_id)
        loaded, time = self._temporal(as_of, timezone)
        self._absent(loaded, record_id, time)
        report = analyse_impact(loaded, record_id, change_kind, time)
        report["time"] = _public_time(time)
        if realisation is None:
            return report
        view = self._resolved_view(loaded, realisation, record_id, time)
        if record_id not in view["ids"]:
            raise ServiceError("revision.context", "The record is outside this realisation context; scoped impact is not reported for it.", record_id)
        keep = view["ids"] | {realisation}
        for key in ("affected", "invalid", "unknown"):
            report[key] = [item for item in report[key] if item in keep]
        # Only domains that own records in this context are in scope (#69).
        in_scope = {owner for record in view["ids"] for owner in view["owners"].get(record, [])}
        for key in ("affected_domains", "unaffected_domains", "unknown_domains"):
            report[key] = [domain for domain in report[key] if domain in in_scope]
        report["scope_domains"] = sorted(in_scope)
        if not view["complete"]:
            report["uncertainty"] = sorted(set(report["uncertainty"]) | {
                "The context is incomplete at this time: " + ", ".join(view["unavailable"]) + "."})
        report["context"] = view_metadata(view)
        return report

    def _resolve_collective(self, intent: str | None = None, as_of: str | None = None, timezone: str = "UTC",
                            max_depth: int = 8, max_nodes: int = 200, proposal_id: str | None = None,
                            supplier_proposals: dict[str, str] | None = None):
        from scl.chronology import parse_cutoff
        from scl.federation import resolve_collective
        from scl.foundations import _public_time

        for name, value, top in (("max_depth", max_depth, 64), ("max_nodes", max_nodes, 5000)):
            if type(value) is not int or not 1 <= value <= top:
                raise ServiceError("query.bounds", f"{name} must be an integer from 1 to {top}.")
        if supplier_proposals is not None:
            self._supplier_proposal_map(supplier_proposals)
            if not supplier_proposals:
                supplier_proposals = None
        if (proposal_id is not None or supplier_proposals) and as_of is not None:
            raise ServiceError("history.scope", "A proposal applies to the current model; omit as_of. Nothing was read.")
        proposal_info = None
        if proposal_id is not None:
            from scl.domain import apply_changes, candidate_findings

            proposal = self.storage.read_proposal(proposal_id)
            if proposal["state"] not in {"proposed", "approved"}:
                raise ServiceError("proposal.state", "Only an open proposal has a candidate to inspect.", proposal_id)
            if proposal["base_revision"] != self.revision:
                raise ServiceError("revision.conflict",
                                   "The proposal's base is not the live model; rebase it with update_proposal, then inspect it.",
                                   proposal_id, retryable=True)
            loaded, _impact = apply_changes(self.storage.load(), proposal, "pending-review")
            findings = candidate_findings(loaded)
            time = {"mode": "proposal", "base_revision": self.revision}
            proposal_info = {"proposal_id": proposal_id, "proposal_revision": proposal_revision(proposal),
                             "state": proposal["state"], "candidate_valid": not findings,
                             "candidate_findings": len(findings)}
        else:
            loaded, time = self._temporal(as_of, timezone)
        if intent is not None:
            self._absent(loaded, intent, time)
            if loaded.by_id[intent].get("type") != "Intent":
                raise ServiceError("record.type", "intent must name a local Intent.", intent)
        cutoff = parse_cutoff(as_of, timezone) if as_of is not None else None
        report = resolve_collective(loaded, self.root, cutoff, self.clock(), intent, max_depth, max_nodes,
                                    supplier_proposals=supplier_proposals)
        if proposal_info is not None:
            report["proposal"] = proposal_info
        report["consumer_time"] = _public_time(time)
        return report

    def _supplier_proposal_map(self, value: dict) -> None:
        import re

        from scl.model import MODEL_ID

        if not isinstance(value, dict):
            raise ServiceError("request.shape", "supplier_proposals must be an object of model_id to proposal_id.")
        own = self.storage.load().model_identity
        for model_id, named in value.items():
            if not isinstance(model_id, str) or not MODEL_ID.fullmatch(model_id):
                raise ServiceError("federation.identity", "supplier_proposals needs a valid model_id.", str(model_id))
            if model_id == own:
                raise ServiceError("federation.overlay", "Name the consumer proposal with proposal_id.", model_id)
            if not isinstance(named, str) or not re.fullmatch(r"proposal-[a-f0-9]{24}", named):
                raise ServiceError("proposal.identity", "Use the proposal_id returned by propose_change.",
                                   named if isinstance(named, str) else None)

    def _review_contributions(self, since: str | None = None, timezone: str = "UTC"):
        from scl.chronology import Journal, parse_cutoff
        from scl.federation import review_contributions

        cutoff = parse_cutoff(since, timezone) if since is not None else None
        return review_contributions(self.storage.load(), Journal(self.storage).entries(), self.root, self.clock(), cutoff)

    def _get_intent_coverage(self, intent: str | None = None, as_of: str | None = None, timezone: str = "UTC",
                             offset: int = 0, limit: int = 20, proposal_id: str | None = None):
        from scl.foundations import _public_time
        from scl.intents import intent_coverage

        proposal_info = None
        if proposal_id is not None:
            # The candidate a reviewer is about to approve, computed in memory
            # and never written (#77). A proposal applies to the live model.
            from scl.domain import apply_changes, candidate_findings

            if as_of is not None:
                raise ServiceError("history.scope", "A proposal applies to the current model; omit as_of. Nothing was read.")
            proposal = self.storage.read_proposal(proposal_id)
            if proposal["state"] not in {"proposed", "approved"}:
                raise ServiceError("proposal.state", "Only an open proposal has a candidate to inspect.", proposal_id)
            if proposal["base_revision"] != self.revision:
                raise ServiceError("revision.conflict", "The proposal's base is not the live model; rebase it with update_proposal, then inspect it.",
                                   proposal_id, retryable=True)
            loaded, impact = apply_changes(self.storage.load(), proposal, "pending-review")
            findings = candidate_findings(loaded)
            time = {"mode": "proposal", "base_revision": self.revision}
            proposal_info = {"proposal_id": proposal_id, "proposal_revision": proposal_revision(proposal),
                             "state": proposal["state"], "candidate_valid": not findings, "candidate_findings": len(findings)}
        else:
            loaded, time = self._temporal(as_of, timezone)
        if intent is not None:
            self._absent(loaded, intent, time)
            if loaded.by_id[intent].get("type") != "Intent":
                raise ServiceError("record.type", "intent must name an Intent.", intent)
            if loaded.by_id[intent].get("status") == "retired":
                raise ServiceError("record.retired", "That Intent is retired at this time; it is not part of the active graph.", intent)
        report = intent_coverage(loaded, intent, set(impact.get("affected_records", [])) if proposal_info else None,
                                 proposal_id if proposal_info else None)
        data = {"intents": self._page(report["intents"], offset, limit), "cycles": report["cycles"],
                "note": report["note"], "time": _public_time(time)}
        if proposal_info is not None:
            data["proposal"] = proposal_info
        return data

    def _export_model(self, as_of: str | None = None, timezone: str = "UTC", realisation: str | None = None,
                      include_sources: bool = False):
        from scl.baseline import build_export, verify_export
        from scl.findings import Finding
        from scl.foundations import _cited_aliases, selected_source
        from scl.model import metamodel_findings

        if not isinstance(include_sources, bool):
            raise ServiceError("request.shape", "include_sources must be true or false.")
        realisation = self._realisation_param(realisation)
        loaded, time = self._temporal(as_of, timezone)
        view = None
        if realisation is not None:
            view = self._resolved_view(loaded, realisation, time=time)
            findings, _unchecked = self._relevant_findings(loaded, time, view, realisation)
            aliases = sorted(_cited_aliases(view["bodies"]))
        else:
            findings = self._relevant_findings(loaded, time)[0] + (metamodel_findings(self.root) if as_of is None else [])
            aliases = sorted(src["alias"] for src in loaded.sources if isinstance(src, dict) and "alias" in src)
        status = {}
        incomplete = list(view["unavailable"]) if view is not None else []
        for alias in aliases:
            source = selected_source(loaded, alias, time, include_bytes=include_sources)
            status[alias] = source
            if (source["status"] not in {"verified", "verified-git", "current"}
                    or (include_sources and "bytes" not in source)) and f"source:{alias}" not in incomplete:
                incomplete.append(f"source:{alias}")
        if findings:
            error = ServiceError("export.invalid", "The selected model is not valid, so it cannot be exported as a validated baseline.")
            error.findings = findings
            raise error
        if incomplete:
            error = ServiceError("export.incomplete", "The selected context is incomplete, so it cannot be exported as a complete baseline.")
            error.findings = [Finding("export.incomplete", f"Unavailable: {item}", realisation or "") for item in sorted(incomplete)]
            raise error
        document = build_export(loaded, time, view, status, include_sources)
        verification = verify_export(document)
        if not verification["verified"]:
            error = ServiceError("export.invalid", "The selected view could not be represented as a valid portable export.")
            error.findings = [Finding("export.invalid", problem, realisation or "") for problem in verification["problems"]]
            raise error
        return document

    def _plan_pin_migration(self, realisation: str | None = None):
        from scl.chronology import Journal
        from scl.legacy import pin_migration_plan

        realisation = self._realisation_param(realisation)
        return pin_migration_plan(self.storage.load(), Journal(self.storage).entries(), realisation)

    def _review_projection_rebaseline(self, packet: dict | None = None):
        from scl.projection_rebaseline import review_packet, verify_packet

        loaded = self.storage.load()
        if packet is None:
            return review_packet(loaded, self.revision)
        return verify_packet(loaded, self.revision, packet)

    def _plan_metamodel_migration(self, target: str = "2.1.0"):
        from scl.foundations import migration_plan
        from scl.metamodel_patch import projection_patch_plan

        loaded = self.storage.load()
        plan = migration_plan(loaded, target)
        if target == plan["from_version"] == "2.1.0":
            plan["projection_patch"] = projection_patch_plan(loaded)
        return plan

    def _classification_file(self):
        from scl.foundations import classification_digest, classification_relative
        relative = classification_relative(self.root, self.storage.config, self.storage.model_location)
        path = self.storage.path(relative)
        payload = path.read_bytes() if path.is_file() else None
        return relative, path, payload, classification_digest(payload)

    def _read_classification(self):
        relative, path, payload, digest = self._classification_file()
        if payload is None:
            return relative, digest, None
        try:
            document = json.loads(payload.decode("utf-8"))
        except (UnicodeError, json.JSONDecodeError) as exc:
            raise ServiceError("classification.shape", "Classification file is not UTF-8 JSON.", relative) from exc
        return relative, digest, document

    def _classification_at(self, as_of, timezone):
        """(relative path, revision, document, time) of the classification at the selected time."""
        from scl.chronology import Journal, classification_at, parse_cutoff

        relative, digest, document = self._read_classification()
        if as_of is None:
            return relative, digest, document, None
        recorded = classification_at(Journal(self.storage, "classification").entries(), digest, parse_cutoff(as_of, timezone))
        if recorded["status"] != "resolved":
            raise ServiceError("history.unavailable", recorded["message"] + " The current classification was not returned.", relative)
        return relative, recorded["revision"], recorded["document"], {"transaction": recorded["transaction"],
                                                                      "recorded_at": recorded["recorded_at"]}

    def _get_classification(self, as_of: str | None = None, timezone: str = "UTC"):
        relative, digest, document, recorded = self._classification_at(as_of, timezone)
        data = {"path": relative, "revision": digest, "present": document is not None, "document": document}
        if recorded is not None:
            data["as_of"] = recorded
        return data

    def _validate_classification(self, as_of: str | None = None, timezone: str = "UTC"):
        from scl.foundations import _public_time, classification_findings
        relative, digest, document, recorded = self._classification_at(as_of, timezone)
        loaded, time = self._temporal(as_of, timezone)
        data = {"path": relative, "revision": digest, "model_revision": self.revision, "time": _public_time(time)}
        if recorded is not None:
            data["classification_as_of"] = recorded
        if document is None:
            return {**data, "validation_status": "valid", "findings": []}
        packed = self._pack_findings(classification_findings(document, loaded, time))
        return {**data, "validation_status": packed["status"], "findings": packed["findings"]}

    def _put_classification(self, document: dict, expected_classification_revision: str):
        from scl.foundations import classification_digest, classification_findings
        if not isinstance(document, dict):
            raise ServiceError("classification.shape", "Classification document must be an object.")
        relative, _path, prior_payload, digest = self._classification_file()
        if expected_classification_revision != digest:
            raise ServiceError("classification.conflict", "Classification changed. Read it and retry.", relative, retryable=True)
        findings = classification_findings(document, self.storage.load())
        if findings:
            error = ServiceError("classification.invalid", "Classification is not valid.")
            error.findings = findings
            raise error
        from scl.chronology import Journal, classification_entry

        payload = (json.dumps(document, indent=2, sort_keys=True, ensure_ascii=False) + "\n").encode()
        journal = Journal(self.storage, "classification")
        count, tail = journal.tail()
        entry = classification_entry(relative, document, classification_digest(payload), count,
                                     json.loads(tail[-1]) if tail else None, self.clock(),
                                     classification_digest(prior_payload))
        self.storage.transaction({relative: payload, **journal.append_writes(entry, tail)})
        return {"path": relative, "revision": classification_digest(payload), "model_revision": self.revision, "validation_status": "valid"}



def execute(root: Path, operation_name: str, **params) -> dict:
    """Construction errors share the same interface contract as operation errors."""
    if operation_name in {"bootstrap_project", "scl_bootstrap_project"} and not (Path(root) / "imk.json").exists():
        # The one operation that runs before a project exists (#75).
        from scl.bootstrap import bootstrap_project
        try:
            created = bootstrap_project(Path(root), **params)
            service = ModelService(root)
            revision = service.execute("get_model_revision")
            validation = service.execute("validate_model")
            created["validation"] = {"status": validation["status"], "findings": validation["findings"]}
            return result(created, revision=revision["model_revision"])
        except ServiceError as exc:
            return result(findings=exc.findings, retryable=exc.retryable)
        except TypeError as exc:
            from scl.findings import Finding
            return result(findings=[Finding("request.shape", f"Invalid bootstrap request: {exc}")])
    try:
        return ModelService(root).execute(operation_name, **params)
    except ServiceError as exc:
        return result(findings=exc.findings, retryable=exc.retryable)
    except (OSError, ValueError, KeyError, TypeError) as exc:
        from scl.findings import Finding
        return result(findings=[Finding("storage.load", f"Cannot load project: {exc}")])
