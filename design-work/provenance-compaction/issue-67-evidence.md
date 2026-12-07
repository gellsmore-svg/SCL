# #67 evidence: compact current records, complete provenance in chronology

## What was already done (874fbca)

- **Compact records.** In 2.1.0 a current record keeps only its latest
  authoring event. Every earlier event is stored once, in the journal entry
  of the transaction that made it, and `get_history` with `id` returns them
  (`authoring` per entry, plus `prior_authoring` for events recorded before
  compaction).
- **Migration on edit.** An existing record with accumulated provenance is
  compacted on its next edit. Its earlier events stay in history, and a
  dated read of the record before compaction returns exactly the earlier
  body. Test: `test_compaction_preserves_legacy_reverse_deltas_and_receipts`.
  It also checks that the trusted replay accepts the transition, and that
  reverse deltas and receipts still reconstruct history.
- **Nothing is capped or deleted.**
- **2.0.0 is unchanged.** Released projects, including SCL's own
  self-model, keep the earlier behaviour.

## Measurement (this PR)

`tests/chronology_benchmark.py 2000 {local|foundation|classification}`:
2,000 real service writes per workload, no Git, then a restart and reads.
One run on the development machine (Python 3.12.3). History verified in
every run.

| Measure | local edits | hot foundation edits | classification writes |
|---|---|---|---|
| Current records file at end | 17.7 KB `records.json` | 15.6 KB `records.json` | 1.1 KB `classification.json` |
| Journal per write | 1,838 B | 1,835 B | 1,053 B |
| Write time, first tenth / last tenth | 115 / 119 ms | 118 / 117 ms | 19 / 19 ms |
| Current read | 5 ms | 5 ms | n/a |
| Dated read, newest / middle / oldest | 130 / 118 / 115 ms | 128 / 115 / 118 ms | oldest document recovered |
| Revision snapshot files | 0 | 0 | n/a |

Before compaction, the same hot-foundation run grew `records.json` from
36 KB to about 1 MB and slowed commits from 122 to 359 ms
(`design-work/chronological-understanding/issue-69-evidence.md`). Now the
current file stays small and write time is flat. The journal is larger per
write (about 1.8 KB, from about 1.05 KB), because complete authoring
provenance now lives there, once, instead of being re-copied into the
current record.

## SCL model

No further change. The owner-directed consolidation amendment (PR #72),
already in the open proposal, carries the provenance-compaction
requirements.
