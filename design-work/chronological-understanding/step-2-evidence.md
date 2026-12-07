# Step 2 evidence: one temporal resolver (#62)

Candidate evidence for `requirement-resolved-realisation-context` and the
amended `requirement-realisation-pins`, `requirement-semantic-impact`,
`requirement-label-group-config` and `requirement-label-validation`. It
does not close #62 and is not model approval.

## What changed

- `context_view(loaded, realisation, time)` builds every scoped view from one
  model state, current or reconstructed by step 1's journal. Foundation
  meaning and local meaning come from that same state, so they cannot come
  from different times (`chronological_view` in `foundations.py`).
- `references` no longer needs a pin. A pin that is present is legacy data:
  it must still be well formed, and it keeps the earlier pin resolver for
  current reads only.
- Every scoped and unscoped read takes `as_of` and `timezone`:
  `get_record`, `find_records`, `get_trace`, `get_dependants`,
  `validate_model` (now also `realisation`), `analyse_impact` (now also
  `realisation`), `get_classification`, `validate_classification`.
  `diff_history` is new.
- Context metadata gains `time` and `foundations`. The identity depends on
  the resolved transaction, not the requested bound.
- The journal records source SHA-256 when it changes. A dated read verifies
  the working file, or an explicit git ref, against it.
- `put_classification` records its documents in `history/classification/`.
- An incomplete view no longer certifies classification, and a realisation
  validation refuses an incomplete context.

## Acceptance, test by test (`tests/test_temporal_resolver.py`, 15 tests)

| Acceptance clause | Test |
|---|---|
| A new reference needs no pin; current follows a shared change without editing the reference | `test_current_follows_shared_change_without_editing_the_reference` |
| One cutoff gives matching foundation and local meaning; identity reflects what was resolved | `test_one_cutoff_resolves_foundation_and_local_meaning_together` |
| Dependency closure, search and dependants at the selected time | `test_dependency_closure_follows_the_selected_time` |
| Ownership and authority at the selected time | `test_ownership_and_authority_follow_the_selected_time` |
| Consumers at different dates, no reference edits | `test_consumers_read_at_different_dates_without_changing_references` |
| Missing old history does not become current | `test_missing_history_and_absent_contexts_are_not_answered_from_now` |
| Legacy pins are not silently rebased; mixed references refused | `test_legacy_pins_are_not_rebased_and_mixed_references_are_refused` |
| Source bytes match the selected time | `test_source_bytes_must_match_the_selected_time` |
| Historical classification uses historical declarations and assignments | `test_classification_is_judged_with_the_model_and_labels_of_one_time` |
| Unrecorded classification edits are not dated | `test_classification_edited_outside_the_service_is_not_dated` |
| Incomplete contexts cannot certify classification | `test_incomplete_contexts_cannot_certify_classification` |
| Conformance refuses incomplete contexts | `test_validation_of_a_context_refuses_an_incomplete_one` |
| Impact follows actual dependencies at the selected time | `test_impact_follows_current_consumers_at_the_selected_time` |
| History and diff inspection | `test_diff_reports_what_changed_between_two_times` |
| Reads never write | `test_scoped_reads_do_not_write` |

Each test except the no-write check fails on the code before its part of
step 2 (2a: 9 of 9; 2b and 2c: 5 of 6 on the 2a code, the sixth being the
no-write check).
Full suite: 198 tests pass with the MCP and PQ extras. `validate-framework.py`
and `imk validate --strict` are valid.

## Choices made (mechanics, not owner decisions)

- A dated whole-model validation checks the recorded model only. The
  metamodel and question-register checks read current files, so the result
  lists them under `not_checked` and does not imply they passed then.
- A realisation that mixes legacy pins with ordinary references is refused
  whole, current or dated, because its meaning would come from two times.
- Under `revision` impact, an ordinary reference whose context is
  incomplete is `unknown`, not unaffected.
- Changed `CONTEXT_UNRESOLVED` wording to be time-neutral. No test
  depended on it. `get_metamodel` now says a Realisation references a
  foundation by identity, with no pin required.

## Not yet done

- Legacy pins remain on the compatibility path. Step 3 migrates them
  explicitly and preserves the earlier revision files and evidence.
- `foundation_revision_writes` still mints `revisions/<sha>.json` for
  legacy pins on commit. Step 3 decides its future.
- Effective time is not implemented.
