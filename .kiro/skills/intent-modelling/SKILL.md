---
name: intent-modelling
description: Create, review, extend and validate Intent → Outcome → Model → Requirement models through the SCL semantic API. Use for traceability, impact analysis, modelling interactions, reverse engineering, proposal review and governed integration.
---

# Intent modelling

Maintain why work exists, its observable outcomes, the interactions that produce them,
and the requirements constraining those interactions. Use the model service for authoring.
Reading the canonical model files, generated traceability, and the question register is fine.
Direct modification of those files is unsupported.

## Start with existing meaning

1. In a directory with no `imk.json`, create the project with `scl_bootstrap_project`
   (CLI: `imk api bootstrap_project`); never hand-write the scaffold.
   Call `scl_get_context` with a short query. Without MCP, use
   `imk api get_context --json '{"query":"reason"}'` (or the installed `scl` command).
   Use the returned model revision, sources, constraints and operation names.
2. Use `scl_find_records`, `scl_get_record` and `scl_get_trace` to find reusable identities.
   Use `record_id` for `get_record` and `get_trace`. For exact CLI parameters, call
   `get_api_schema` with `operation` (for example `get_record`).
   Keep queries focused; use `offset` and `limit` (maximum 100). Reading the model files directly is also fine.
3. Read relevant source evidence. Keep stated facts, direct derivations and AI inferences distinct.
   Query `scl_get_metamodel` for the supported `iomr-evolved` 2.0.0 contract.

## Model the chain

| Layer | Question | Required detail |
|---|---|---|
| Intent | Why does the work exist? | A purpose that survives a change of solution |
| Outcome | What observable change fulfils it? | `metadata.measure` |
| Model | Which interaction produces it? | Participants, interaction kind and any ordered steps |
| Requirement | What constrains that interaction? | SHALL statement and `metadata.acceptance` |

`delivers` connects Outcome to Intent; `serves` connects Model to Outcome;
`specifies` connects Requirement to Model. Every chain must reach an Intent and
higher layers must have lower-layer coverage. A Model needs `involves` links to
at least one Actor and one System for `human-system`, or two Systems for `system-system`.
Step endpoints must be participants. `refines` remains same-type with the existing depth limit.

## Propose, validate, review, commit

- For one Requirement under a known Model, call `scl_add_requirement` with
  `parent_id`, `expected_revision` and `record`. Omit the id to generate it from the name.
  Supply a description, acceptance, evidence and an inference explanation when inferred.
  The service creates the link, detects duplicates, validates the whole candidate and returns a preview.
- Use `scl_add_model` with `participants` and `related_changes` for a complete interaction.
  Related records and links form one transaction; intermediate states need not validate.
- Use `scl_propose_change` for other coherent transactions. Supported changes:
  `add_record`, `update_record`, `add_relationship`, `remove_relationship`,
  `retire_record`, `declare_source`, `capture_source`, `add_question`,
  `update_question`, `migrate_metamodel`. No record deletion is exposed.
- Change the metamodel version only with the `migration_change` that
  `plan_metamodel_migration` returns, proposed on its own. Never edit `imk.json` or
  `metamodel.json` by hand: the trusted boundary rejects it. `model_id` is required
  for 2.1.0 and cannot change once set. Rebase open proposals afterwards.
- `capture_source` copies a whole UTF-8 project file, up to 32 MB, into `{model}/sources/`
  and cites that copy. Line endings stay as they are in the file. It does not delete the original. `add_question` compiles one question into
  `meta/open-questions.md`, the only register inside the SCL project (`meta/` and the model
  directory; unrelated files elsewhere in the repository are not registers). `validate_model` checks a product model and that register
  without the framework release layout.
- Read `validation_status` and `validation_findings` inside `data`, even when the
  operation status is `ok`: storing a draft does not mean its candidate is valid.
- Fix findings with `scl_update_proposal`. Pass both `expected_revision` and
  `expected_proposal_revision`. Refresh/rebase on conflict; never silently overwrite.
- Present the proposed meaning, reused records, inferences and destructive impact for review.
  Call `scl_preview_change` to read the candidate. Review is distinct from validation.
  Do not claim an inference was human-authored.
- Call `scl_approve_change` with the reviewer `identity` and `expected_revision`.
  A human-authored origin does not commit by itself. Commit still requires this call.
  A detached ML-DSA signature is optional. Pass `signature` only when the host set
  `SCL_ALLOWED_SIGNERS` outside the checkout. The signature is standard base64 of
  raw ML-DSA over the canonical approval payload, context `scl-iomr-v1`. Most reviews do not.
  A recorded reviewer identity is not authentication. Do not fabricate a human approval or a signature.
- Call `scl_commit_change` only after approval. It rechecks the revision and
  candidate and writes canonical records, relationships, provenance and generated documents.
  Confirm `committed_revision`; no separate regeneration is needed.
- Use `scl_reject_proposal` to withdraw an open proposal. This is a caller withdrawal,
  not an authenticated human rejection. Do not delete the audit record.

CLI operations have the same names without `scl_`:
`imk api add_requirement --json '{...}'`. Supply JSON inline, via stdin (`--json -`),
or from a request file (`--json @request.json`). The file is an API request, not canonical storage.
See `docs/api-modelling.md` for complete examples and configuration.

## Evidence and lifecycle discipline

Use `metadata.basis`: `stated` for a source's statement, `derived` for a direct
consequence, `inferred` for judgement. Record `metadata.inference` for inferred records.
Cite evidence as `alias:path#anchor` only after checking it. New source declarations
can be proposed with `declare_source`; its file bytes are covered by review.

Use status only as an optional informational taxonomy label. Omit it unless useful.
Do not infer approval, applicability or readiness from a label; follow the active model
within its scope and explicit constraints. Do not use a label to block reasoning or work.
Record actual gaps and evidence independently from labels. Proposal lifecycle is separate.
On integration, inferred basis becomes `derived`; supplied record status is preserved.
Original basis, inference, evidence and review identity remain in provenance.
Each provenance entry also keeps `claimed_basis`, the basis the record carried as
submitted. It is a claim, not authority: an owner-stated record carried in an
`ai-inferred` proposal still integrates as `derived`, but stays distinguishable from
the agent's own inferences without reading proposals.
Retire through `retire_record` with a same-type successor. Never remove historical records.

Do not hand-edit generated traceability or role narratives. Read-only exports remain available.
Legacy Cairn slices can be imported with `scl_import_slice`, then completed and reviewed.
Do not call the removed `integrate_slice` writer. For recovery, follow the administrator
procedure in `docs/api-modelling.md`; do not improvise changes to canonical files or receipts.

## Experimental 2.1.0 candidate

This note does not change the 2.0.0 contract above.
A project may opt into `iomr-evolved` 2.1.0 by setting both `imk.json` and
`metamodel.json` to that version. The SCL framework self-model stays 2.0.0.
Read `docs/metamodel-2.1.0.md`. The meaning of a record is the claim it states.
A source reference, a provenance note, and a status label are not that claim
and are not proof. A validator does not establish that the wording is true.
Put the claim itself in `description`; never a note about the source row.
Do not write `metadata.statement`; if a record still has one that differs
from the description, ask the author which wording states the meaning.
A new metadata field must first be classified in `semantic_projection`.
Give each claim a `warrants` list with kind, grounds and rationale; when no
grounds are known, say so with an `unresolved` warrant rather than inventing one.
Put where a claim was asserted (a status row) in `attribution`, never in grounds.
Express consumer vocabulary as `namespace:label` roles. Link the nearest
entities, one linkage per pair with both directions inside it; keep an n-ary
relation only for meaning that no pair states.
In 2.1.0, refine an Intent into genuinely more specific purposes to any depth,
with several parents where meaning requires, never in a cycle. Do not add a parent
Outcome only because children exist. Give each leaf purpose its own Outcome, or say
what is unknown in `metadata.gaps` while discovery continues (an optional `partial` label is informational).
`get_intent_coverage` reports coverage, `traceable` and `product_ready` with its `blockers` (open questions naming a record in `Blocks`, uncommitted changes, gaps), also for an open proposal (`proposal_id`) before approval. Name blocked record ids in a question's `Blocks`. Structural validity
and fulfilment need their own checks.
To show that another model's purpose contributes to yours, declare your
`model_id` in `imk.json`, list the supplier in your `federation.json`, and add
`contributes_to` from `supplier::intent-id` to your own Intent. Use an id read
from the supplier, never a guessed one. Never edit the supplier or copy its
records. A contribution is not your coverage, refinement or proof of fulfilment.
Use `resolve_collective` to follow refining Intents, explicit dependencies and
contributions. The requesting model's catalogue controls access throughout.
Use `review_contributions` for changes to the supplier Intent or the
dependencies it uses. Rebind a retired target through your own reviewed change.
History is recorded on every commit. A `references` link needs no pin: a
realisation follows current meaning. To see earlier understanding, pass `as_of`
(a date means the end of that local date; `timezone` defaults to UTC), or use
`get_history` and `diff_history`. Never add a pin or baseline to keep history.
Move a legacy pin only through `plan_pin_migration` and a reviewed proposal.
Use `get_history` with the record `id` for earlier authoring provenance. A product
that needs a fixed baseline asks for `export_model`. Check completeness and
`not_checked`, especially when an export lists external references or omits source
bytes.
OQ-003 through OQ-007 are open in `meta/open-questions.md`. Do not treat the
candidate as a release.
