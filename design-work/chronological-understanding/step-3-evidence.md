# Step 3 evidence: explicit legacy pin migration (#62)

Candidate evidence. It does not close #62 and is not model approval.

## What changed

- `src/tooling/scl/legacy.py` and the read-only operation
  `plan_pin_migration`. For each pinned reference it reports the archive
  status, the meaning compared with the current foundation (`unchanged`,
  `diverged` with record ids, `unknown`), the recorded interval in which the
  foundation had that meaning (from the verified journal, or `null` with a
  reason), and the proposal changes to apply.
- A dated scoped read of a still-pinned realisation resolves where each pin
  equals the recorded foundation meaning at that cutoff. Elsewhere it stays
  `history.legacy`.
- `get_record` with `revision` labels an archived snapshot `dated: false`.

## Representative consumer (`tests/test_pin_migration.py`, 5 tests)

Contract A is added and pinned by delivery and verification. Contract B
moves the foundation, and delivery re-pins to B.

| Consumer | Plan | After explicit migration |
|---|---|---|
| delivery (pin B) | `unchanged`, recorded from 11:00, still current | trace identical before and after |
| verification (pin A) | `diverged` in `requirement-input-bound`, recorded 10:00 to 11:00 | current reads follow B by decision; reads dated 10:30 still give A; dated 11:30 is `history.legacy` because pin A then named a meaning the model no longer held; the removed pinned edge is in `diff_history` |
| research (fixture pin `rev-2026-12-06`) | archive `unavailable`, meaning `unknown`, undated: "No recorded transaction had this foundation meaning." | not migrated |
| any, on a project with no journal | history `unrecorded`, every pin undated | dated reads `history.unavailable` |

Also tested: the plan writes nothing. Every archived revision file is
byte-identical after migration and still readable by revision. A local edit
after migration changes the local revision and identity, not the foundation
digest.

All five tests fail on the step 2 code. Full suite: 203 tests pass.

## Choices made

- The migration is a plan plus an ordinary proposal. A dedicated write
  operation would bypass the review that makes the consumer's move a
  decision.
- A recorded interval is found by computing the foundation's digest after
  each recorded transaction, walking back from now. It is exact and costs
  one contract digest per transaction. That is acceptable for an explicit,
  occasional plan.
- The digest of a reconstructed foundation uses the source bytes present
  now. A pin whose foundation cites a source that has since changed will
  not match its recorded interval, and is reported undated rather than
  wrongly dated.

## Review point

New pins can still be authored. The schema already calls `pin` a deprecated
input for legacy compatibility only. Rejecting new pins would change many
earlier tests that exercise pin mechanics, including the Slice D
behavioural test. Step 4 moves that test to dates. **Proposal:** once step 4
lands, reject new pins outside a migration, and keep reading existing ones.
