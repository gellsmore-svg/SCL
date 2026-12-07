# Step 4b evidence: representative RS sample (#62, #39)

Evidence that the chronological model represents complex, cross-domain,
evolving understanding. It adjudicates no theology or physics, records no
author decision, and applies nothing to Relational Substrate. RS PR #24
(`review/p3-metamodel-proving-ground` at `26e8ba2`) is unchanged and
unmerged. Its manuscripts and its 37 pending capture proposals are
untouched. The only change made to the RS worktree was removing an empty,
untracked `.scl/lock` that earlier SCL read-only runs had left there.

## How it was produced

`rs-sample/run_rs_sample.py --rs <RS checkout>` copies only what the model
needs into a scratch directory with no `.git` (configuration, `meta/`,
`revisions/`, `classification.json`, `.scl/` proposals and receipts, the four
cited source files and the generated documents). It then drives the real
SCL service with a fixed clock. Every scratch write is approved as
`scratch-demonstration`, not the author. `rs-sample/report.json` is the full
output of the run recorded here.

Scratch configuration only: the shipped `semantic_projection` was added to
the copy's `metamodel.json`. In RS this is author decision 20, and it is
still open there.

Timeline (scratch times, 7 December 2026, UTC):

| Time | Transaction | Change |
|---|---|---|
| before 13:00 | none | no recorded chronology |
| 13:00 | 1 | explicit migration of the four legacy pins, using `plan_pin_migration`'s changes |
| 13:05 | classification 1 | the existing classification recorded through the service |
| 14:00 | 2 | the Slice D candidate epistemic change set (`rs-pr24-candidate-changes.json`) |
| 15:00 | 3 | synthetic edits: research-local wording, one `linkage-primacy-runtime` rationale |
| 15:05 | classification 2 | synthetic: book labels `proposition-relational-primacy` `book-adopted` |

Synthetic edits end with "[Synthetic scratch demonstration edit; not an
author position.]".

## Results (from `report.json`)

**Legacy pins, before any history.** `plan_pin_migration` reports history
`unrecorded`. All four pins (`b44a19a9…` for book, delivery and
verification; `d71d5498…` for research) have archive `partial` (legacy
envelope), meaning `unknown`, and are undated: "This project has no recorded
chronology." A dated read is `history.unavailable`. Nothing is invented for
the time before 13:00.

**Claims, adoption and kind preserved.** In all six Propositions, adoption
and `statement_type` are identical before and after the epistemic
migration: created-world (premise, adopted), relational-primacy (hypothesis,
provisional), runtime-order (definition, undetermined), admissibility
(inference, adopted), coherence-not-truth (hypothesis, rejected) and
admissibility-created (hypothesis, provisional). Descriptions are
unchanged. Every warrant that cited only the claim's own sentence is now
`unresolved`, and that sentence is kept as `attribution` (one per claim;
runtime-order had none).

**The earlier shape stays readable by date.** `proposition-runtime-order`
as of 13:30 has `warrant: {kind: unresolved}` and `role: "working
definition"`. Current has `warrants: [{kind: unresolved, rationale: …}]`
and `roles: ["rs:working definition"]`.

**Two purposes, one foundation, independent evolution.** Reading
`proposition-relational-primacy`, which both contexts consume:

| Context | 13:30 (tx 1) | 14:30 (tx 2) | current (tx 3) |
|---|---|---|---|
| book identity | `9e3f4c72…` | `cca75055…` | `cca75055…` |
| book local revision | `abddce54…` | `abddce54…` | `abddce54…` |
| research identity | `6460b14a…` | `19a8fbfc…` | `20aedc72…` |
| research local revision | `97905d8f…` | `97905d8f…` | `a0eb933d…` |

The foundation digest changes once, at transaction 2, for both contexts.
Research's local edit at transaction 3 changes research only. The book's
`diff_history` from 14:30 to now is empty. Both contexts are resolved and
complete at every time, and `validate_model` passes for each, current and as
of 13:30. In dated reads, the three cited manuscripts (`cbo-alevel`,
`cbo-bachelors`, `cbo-second-edition`) verify by the SHA-256 the journal
recorded. In current reads they are `current`.

**Classification by time.** As of 14:30, book labels the claim
`book-provisional` and research `research-provisional`. Currently, book has
`book-adopted` (synthetic) and research is unchanged. Classification
validates at both times.

**History.** Three transactions from 13:00, verified, with no gaps. The
whole-model `diff_history` from 13:30 to now lists the six Propositions,
`linkage-primacy-runtime` and `requirement-research-local` as changed, and
nothing else. The linkage surface still lists all three linkages.

## What this does not show

- Real grounds for any claim. They belong to RS (Q21) and remain
  `unresolved`.
- Any computational test of RS knowledge (Q24 removed it).
- Dated reads before 13:00. RS has no recorded chronology before its first
  journaled commit, and none is invented.
- Linkages inside realisation contexts. A linkage is not foundation-governed
  in this model and no realisation depends on one, so the book diff does not
  show the linkage edit. Whether linkages should join a context's closure is
  for review.
