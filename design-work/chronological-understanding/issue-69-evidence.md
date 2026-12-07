# #69 evidence: chronology-first cleanup and correctness

Bounded fixes after #63, with no new architecture. Stacked on #73 (#65), so
it includes #64 and #65. It does not close #69.

## Owner direction applied

- **Legacy pins.** Pins were never used in real products, so there is no
  further authoring support. `add_relationship` with a `pin` is now
  `realisation.pin`. Existing pins and archives stay readable and verified,
  and migrate explicitly through `plan_pin_migration`.
- **Foundation snapshots.** These are no longer generated. Commit, preview
  and the trusted governance replay no longer write
  `revisions/<sha>.json`. `foundation_revision_writes` and its helpers are
  removed. History is the journal.
- **Historical metamodel validation** is not a release requirement and is
  not built. Dated validation discloses what it did not check.
- **Effective time** is not implemented and is marked as not needed unless
  a requirement emerges (schema and docs).

## Correctness fixes

| #69 finding | Fix | Test (fails on the previous part's code) |
|---|---|---|
| A current read attaches the last transaction without checking the state | A transaction is named only when the live revision is the one it committed; otherwise `unrecorded_changes` plus `last_recorded` | `test_a_current_read_does_not_attribute_unrecorded_changes` |
| A hand edit to classification, followed by a service write, hides the interval | Each recorded write keeps the digest of the file it replaced; a mismatch makes that interval unavailable | `test_a_hand_edit_between_recorded_classification_writes_is_not_hidden` |
| Dated structural validation reads live source files | Evidence is checked against the selected time's bytes (working file with the recorded digest, or an explicit git ref's bytes), else listed under `not_checked_sources` | `test_dated_validation_checks_evidence_against_the_bytes_of_that_time`, `test_dated_validation_uses_bytes_from_an_explicit_git_ref` |
| Scoped validation filters by record id and drops relationship findings | Keeps findings on context records, on relationships inside the context, and model-wide findings | `test_scoped_validation_keeps_relationship_findings_inside_the_context` |
| Scoped impact accepts out-of-context targets and reports unscoped domains | `revision.context` for outside targets; domain lists limited to `scope_domains` | `test_scoped_impact_refuses_outside_targets_and_scopes_domains` |

## Pin-era tests

Tests that authored pins now treat pins and archives as legacy input,
written to disk by `tests/legacy_pins.py` as the earlier candidate wrote
them. They still prove legacy reading, refusal of corrupt archives, and
explicit migration. The migration tests use a realistic upgrade: contract
A, its archive and its pins exist before recorded history begins. New
assertions:
- a foundation edit writes no snapshot, and the reviewed transition still
  replays exactly;
- a new pin is refused, and existing pins are untouched.

## Hot foundation edits

`tests/chronology_benchmark.py 2000 foundation`: 2,000 commits, each
changing shared foundation meaning (`foundation_change`).

| Measure | Value |
|---|---|
| Revision (snapshot) files written | 0 (the earlier code wrote two per foundation-changing commit) |
| Journal bytes per commit | 1,055, flat; 8 segments; history verified |
| Commit, first tenth / last tenth (ms) | 122 / 359 |
| Current `get_record` (ms) | 10 |
| `as_of` newest / middle / oldest (ms) | 127 / 111 / 114 |

The commit-time rise comes from `records.json` growing from 36 KB to about
1 MB. All the edits hit one foundation record, and every edit appends to
its `metadata.provenance`. That is #67. Snapshot writing no longer
contributes.

## Results

Full suite: 235 tests pass with `.[mcp,pq]`. `validate-framework.py` and
`imk validate --strict` are valid.
