# Chronology-first candidate: integrated review (#62)

The review gate for the chronology correction on
`design/chronological-coherent-understanding` (draft PR #63). It covers the
integrated branch, not a sum of green slices. Nothing here is model approval
or release approval, and it closes no issue.

## What is on the branch

| Step | Commit | Evidence |
|---|---|---|
| Proposal amended to the owner-directed chronology request | `2157df3` | this file, "Governance" |
| 1. Recorded chronology: journal, `as_of`, `get_history` | `ca39465`, `0eed95e` | `step-1-evidence.md` |
| 2. One temporal resolver for every scoped operation; classification history; `diff_history` | `1a517ee`, `b88359e` | `step-2-evidence.md` |
| 3. Explicit legacy pin migration | `2bbf18f` | `step-3-evidence.md` |
| 4a. Product verification by date or validated export | `5412f41` | `step-4a-product-evidence.md` |
| 4b. Representative RS sample; content-based context identity | `696f7ce` | `step-4b-rs-sample-evidence.md` |
| 5a. Integrated review: closure over warrants and contained linkages; schema and skill reconciled | `81d003a` | this file |
| 5c. Proposal: OQ-004 and OQ-002 re-evaluated; one acceptance refinement | this commit | this file |

## The six residual technical areas (design basis)

| Area | Where it stands | Evidence |
|---|---|---|
| Complete scoped validation and impact | `validate_model`, `analyse_impact`, `validate_classification` take `realisation` and `as_of` and use the same view as reads | `test_temporal_resolver`: impact, validation and classification tests |
| Reject incomplete verification | A realisation validation is `context.incomplete`; an incomplete view certifies no classification; the harness exits 3 before running; `export_model` is `export.incomplete` | `test_validation_of_a_context_refuses_an_incomplete_one`, `test_incomplete_contexts_cannot_certify_classification`, `test_unresolved_incomplete_and_unmapped_contexts_do_not_run` |
| Verify source identity | The journal records each source's SHA-256 when it changes. A dated read verifies the working file, or the source's explicit git ref, against it. Git is never the temporal authority | `test_source_bytes_must_match_the_selected_time`; RS sample: three manuscripts verified by date |
| Reconstruct historical local meaning without manual baselines | Foundation and local meaning come from one reconstructed state; no pin, baseline or snapshot is created by the user | `test_one_cutoff_resolves_foundation_and_local_meaning_together`, `test_journey_reconstructs_every_cutoff_after_restart` |
| Complete relevant semantic dependency closure | `depends_on` and warrant grounds and targets; a linkage joins when all its endpoints are in the context. Found in this review: closure had followed `depends_on` only | `test_closure_follows_warrants_and_contained_linkages` |
| Prove lossless consumer migration | `plan_pin_migration` plus a reviewed proposal; archive byte-identical; removed pins kept in history; dated reads resolve where the pin equalled recorded meaning; an unchanged pin migrates with identical trace | `test_pin_migration` (5 tests); RS sample |

All current and dated modes use one model and one resolver. No read falls
back to now. Structural validity is not claimed as semantic truth or
product conformance.

## Gates run on `81d003a`

| Gate | Result |
|---|---|
| `python3 validate-framework.py` | VALID, 0 errors |
| `./imk validate --strict` | VALID, 0 errors |
| Full suite with `.[mcp,pq]` | 206 tests pass, none skipped, including real MCP stdio and schema parity, keyless default approval, and ML-DSA-44/87 signing with configured signers |
| `imk export markdown` against `TRACEABILITY.md` | byte-identical |
| `tests/evaluate_agent_workflows.py` | exit 0 |
| 2.0.0 and frozen kits | no change against `main` to `releases/`, `release-candidates/`, `iomr-manifest.json`, the 2.0.0 schema, the framework self-model (still 2.0.0) or its generated documents |
| GitHub `scl` workflow (Python 3.11, 3.12, 3.13) | success |
| GitHub "IOMR authoritative boundary" | `startup_failure`. **Pre-existing:** it fails the same way on GPT's own first commits on this branch, on #58–#61, and on nearly every PR branch since `feat/mldsa-approval`. GitHub refused to start the job, so no candidate code ran. Not changed here, because it is trusted CI |

Performance (2,000 real commits, `tests/chronology_benchmark.py`): about
1 KB of journal per commit, flat. Dated reads take about 110 ms at any depth.
Current reads take about 10 ms. Commits take 130 to 330 ms, and the rise
comes from the existing provenance growth of `records.json`.

## Fixed during the review of the integrated stack

These are defects I found in my own earlier steps, not only in new code:

1. Whole-body journal entries grew quadratically with appended provenance.
   Now a reverse delta, with an appended list undone by truncation (step 1).
2. The gap locator compared against the wrong digest and passed by
   coincidence. Gaps are now found by adjacent recorded states, and the test
   would catch the old error (step 1).
3. Dated reads copied whole records at every undo step, taking 6 s at depth.
   They now undo in place, taking 110 ms (step 1).
4. The context identity included the requested bound, then the transaction,
   so it changed on unrelated commits. It is now the resolved meaning only
   (steps 2, 4b).
5. An incomplete but resolved view still certified classification
   (step 2b).
6. Closure ignored warrants and linkages (step 5a).
7. `get_metamodel` still told clients that a Realisation needs a pin
   (step 2).

## Governance

`proposal-5dbad8f809ee533e576b07d8` is amended through `update_proposal`
only. It has 41 changes, is valid, and is still `proposed`. It holds:

- the owner-directed 39-change request from `iomr-update-request.json`, with
  one service-found correction (`model-chronological-understanding` is
  `human-system`);
- one acceptance refinement the implementation exposed, on
  `requirement-resolved-realisation-context`: the context identity reflects
  the resolved meaning only and does not change on an unrelated commit;
- `update_question` for OQ-004 and OQ-002. Both stay `open`. Their
  Resolution records the candidate direction and evidence. OQ-004's pin
  wording predates the correction. Rewriting a question's wording would
  rewrite its history, so it is left for the owner.

No approval was recorded. The request file in this directory matches the
proposal's content.

## Owner decisions still open

1. **Approve the proposal**, or say what must change. The code stays
   experimental until then.
2. **Issues.** Recommendation only; none is closed:
   - #62: its acceptance is met by steps 1–5 and the evidence above.
     Close after you review this branch.
   - #47 and #49 were framed around pins. Their remaining substance (semantic
     revision, contextual resolution, classification at consumed
     identities) is implemented chronologically. Close with #62, or re-word.
   - #46, #48 and #50: implemented in iteration 4 and kept here. Their
     OQs (005, 007, 003) remain open by design.
   - #51: the date and export proof is in step 4a. It can close once you have
     reviewed that evidence.
   - #39 and #40 stay open as review and release gates. #23 is separate.
3. **New pins.** They can still be authored, although the schema calls them
   legacy-only. Recommendation: reject new pins outside a migration now
   that the behavioural proof uses dates.
4. **Journal for 2.0.0 projects.** It is written for every project,
   including the framework self-model, as storage. Say if 2.0.0 should be
   excluded.
5. **Provenance growth in `records.json`.** This predates the branch.
   Consider a cap, or moving provenance into the journal now that history
   exists.
6. **Effective time** (when a claim applies, as distinct from when it was
   recorded) is in the schema, but not implemented.
7. **Dated whole-model validation** checks the recorded model, but not the
   metamodel file or question register as they were then. It lists them as
   `not_checked`.
8. **The governance workflow startup failure**, which predates this branch.
9. **RS.** Q20, Q22 and Q23 are answered in the design basis. Applying the
   migration in RS needs the author's own proposal and approval there. Real
   grounds (Q21) belong to RS. Nothing has been applied to RS.

## Not done, deliberately

No release, no RS merge, no manuscript or pending-capture change, no edit
to the canonical model or receipts, no fabricated approval, and no issue
closed.
