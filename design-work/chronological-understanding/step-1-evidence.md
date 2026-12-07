# Step 1 evidence: recorded chronology (#62)

Candidate evidence for `requirement-recoverable-semantic-chronology`. It does
not close #62 and is not model approval. `proposal-5dbad8f809ee533e576b07d8`
is amended and valid, and still `proposed`.

## What is implemented

- `src/tooling/scl/chronology.py`: the semantic state, journal entries,
  reverse deltas, chain verification, gap detection, cutoff parsing and
  reconstruction.
- `commit_change` appends one entry in the same recoverable transaction as the
  canonical files, through `JsonStorage.commit(..., history=...)`.
- `get_record` and `find_records` take `as_of` and `timezone`, unscoped only.
- New read operation `get_history`. CLI and MCP get it from `OPERATIONS`.
- Documented in `docs/metamodel-2.1.0.md`, section "Recorded chronology".

## Acceptance, test by test (`tests/test_chronology.py`, 10 tests)

| Acceptance clause | Test |
|---|---|
| A no-Git project with edits, relationship removal, ownership, warrant and retirement changes; restart; every earlier cutoff reconstructed | `test_journey_reconstructs_every_cutoff_after_restart` |
| Tied times have one atomic order; a clock step back cannot reorder | `test_tied_times_have_one_order_and_the_clock_never_reorders` |
| Date-only boundary and timezone are explicit | `test_date_only_boundary_is_the_end_of_the_local_date` |
| A later correction does not backdate earlier knowledge | `test_a_later_correction_does_not_backdate_earlier_knowledge` |
| Audit provenance survives fields the projection excludes | `test_operational_fields_and_audit_survive_in_history` |
| Unrecorded history is diagnosed, never absorbed | `test_unrecorded_changes_are_diagnosed_not_absorbed` |
| One atomic transaction | `test_a_failed_commit_leaves_neither_model_nor_journal_changed` |
| Reads do not write | `test_reads_do_not_write_and_scoped_as_of_is_refused_for_now` |
| CLI parity | `test_cli_reads_history_and_as_of` |
| No full-model copy per change | `test_growth_is_per_change_not_per_model` |

All ten fail on the previous code, which has no `as_of` or `get_history`.

## Many-change measurement

`tests/chronology_benchmark.py 2000`: 2,000 real propose, approve and commit
cycles on the coherent example, rotating edits over five records, then a
restart and reads. One run on this machine:

Before the two read and commit optimisations (whole-record copies on undo,
and reading the whole journal on every commit):

| Measure | Value |
|---|---|
| Journal bytes per commit | 1,058 (flat: 1,054 at 200 commits) |
| Journal segments | 8 |
| Commit, first tenth / last tenth (ms) | 122 / 346 |
| Current `get_record` (ms) | 8 |
| `as_of` newest / middle / oldest (ms) | 127 / 4,603 / 6,139 |

After the optimisations (undo in place; a commit reads only the last
segment), same machine, same workload:

| Measure | Before | After |
|---|---|---|
| Journal bytes per commit | 1,058 | 1,058 |
| Journal segments | 8 | 8 |
| Chain verified, no gaps | not checked | yes |
| Commit, first tenth / last tenth (ms) | 122 / 346 | 130 / 328 |
| Current `get_record` (ms) | 8 | 10 |
| `as_of` newest / middle / oldest (ms) | 127 / 4,603 / 6,139 | 131 / 117 / 109 |

A dated read now costs about the same at any depth: one copy of the
model and its digest dominate, not the number of later transactions. The
commit time still rises because `records.json` grows from about 34 KB to about 1 MB
through appended provenance (finding 3 below). The journal no longer
contributes to that rise.

## Findings while building

1. Storing whole previous bodies grew quadratically. The service appends
   to `metadata.provenance` on every commit, so a record edited many times
   carried its whole provenance into each entry. Reverse deltas fixed this:
   only changed keys are kept, and an appended list is undone by truncation.
2. The first gap-locating walk compared each undone state with the entry's
   own recorded prior state. That always matches, because the prior state
   already contains any hand edit. Gaps are now found by comparing each
   entry's prior state with the state the previous entry recorded. The test
   puts the gap after the second of two recorded commits, so naming the
   wrong transaction would fail.
3. The canonical `records.json` itself grows with provenance. In the
   benchmark it went from 34 KB to about 1 MB. That growth predates the
   journal, and it makes load, validation and document generation slower
   regardless. It is visible in the rising commit time. It is not changed
   here.

## Choices made (storage mechanics, not owner decisions)

- The journal sits in `{model}/history/` with the model, so it travels
  with it without Git.
- It is outside the reviewed snapshot and the revision token: the commit
  time is unknown at approval, and including it would invalidate every
  approval. Its own digest chain binds it, and each entry names the
  committed revision.
- Reverse deltas from the verified current state, with no forward replay
  from genesis. Current reads cost nothing extra. A dated read costs one
  copy of the model plus the later deltas. Optional checkpoints can be
  added later if deep reads need them.
- The journal is written for every project, including 2.0.0, because it is
  storage, not record contract. **Review point:** say if 2.0.0 projects
  should not get a journal.

## Not yet done (later steps)

- `as_of` with `realisation`, and `as_of` for trace, dependants, validation,
  classification and impact. Step 2: one temporal resolver.
- A diff between two cutoffs. Step 2.
- Classification history: `put_classification` is not journaled yet.
- Effective time, as distinct from recorded time.
- Projects that existed before the journal have no recorded chronology.
  Step 3 decides how a legacy model starts its history without inventing
  dates.
