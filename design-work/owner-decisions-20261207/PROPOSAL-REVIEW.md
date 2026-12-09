# Final SCL model proposal: owner review and approval

Increment A of the #89 programme. Nothing here approves the proposal. The
approval and commit below are yours to run, under your own reviewer
identity. No approval, receipt or signature has been created on your
behalf.

## What to approve

| | |
|---|---|
| Proposal | `proposal-5dbad8f809ee533e576b07d8` |
| State | `proposed`; one reviewer approval required (no signature unless `SCL_ALLOWED_SIGNERS` is set) |
| Proposal revision | `13352b691d773968beedc1d3e047c097432f98a0028b0b949547ed534df94e68` |
| Base model revision | `ea35d4086e97303e862e32cfa5b1794f2d4f06d00a397bfaa10bf7828de2449c` (current `main`) |
| Candidate revision | `f1621a5a78c88a3940c9283416ead5f3776113628cdf0390a2da45aaab95993d` |
| Validation | `valid`, 0 findings; nothing destructive; 42 records affected |
| Changes | 80 |
| Generates | `meta/open-questions.md`, `TRACEABILITY.md`, the six `docs/REQUIREMENTS-*` narratives |

What the 80 changes contain:
- **Chronology.** The chronology-first correction (#62/#63) and its consolidation amendment (#72).
- **Intentionality.** Recursive and federated intentionality (#64/#65).
- **Framework issues.** Model updates for #68, #70 and #75–#79.
- **#89 decisions, added in this increment through `update_proposal`:**
  - **Source.** Declares `owner-decisions-20261207` (`design-work/owner-decisions-20261207/decisions.md`), the citable record of #89.
  - **Question register:**
    - OQ-002 and OQ-004 become `resolved`;
    - OQ-006 becomes `resolved` after verifying each acceptance clause in `tests/test_scope_semantics.py` (6 tests);
    - OQ-001, OQ-003, OQ-005 and OQ-007 stay `open`, with your direction recorded.
  - **Journal for released projects.** `requirement-recoverable-semantic-chronology` states that the journal is storage for 2.0.0 and 2.1.0 alike: it changes no released semantics and states the pre-journal gap (decision 4).
  - **Already present:** `requirement-realisation-pins` keeps its id, named "Temporal resolution of coherent understanding" (decision 5).

## Approval commands (yours to run)

From an up-to-date `main` that contains this proposal file:

```sh
./imk api approve_change --json '{"proposal_id":"proposal-5dbad8f809ee533e576b07d8","identity":"<your reviewer identity>","expected_revision":"ea35d4086e97303e862e32cfa5b1794f2d4f06d00a397bfaa10bf7828de2449c"}'
./imk api commit_change --json '{"proposal_id":"proposal-5dbad8f809ee533e576b07d8","expected_revision":"ea35d4086e97303e862e32cfa5b1794f2d4f06d00a397bfaa10bf7828de2449c"}'
```

`commit_change` returns `committed_revision`; it should be the candidate
revision above. If `main` has moved, re-read `get_model_revision` and ask
for a rebase rather than approving a stale candidate.

## Traceability and readiness (of the candidate, before commit)

From `get_intent_coverage` with `proposal_id`:

| Intent | Coverage | Traceable | Ready | Blockers |
|---|---|---|---|---|
| `intent-externalise-context` | direct | yes | no | 3 uncommitted |
| `intent-govern-framework` | direct | yes | no | 3 uncommitted; OQ-001 on `model-interpreter-contract` |
| `intent-preserve-coherent-context-across-uses` | direct | yes | no | 30 uncommitted; OQ-003 on `model-domain-linkage`; OQ-005 and OQ-007 on `model-epistemic-integrity` |

"Uncommitted" clears on commit. The open-question blockers stay by your
decision: OQ-001, OQ-003, OQ-005 and OQ-007 await real evidence. Nothing is
labelled product-ready.

## Accepted, implemented, verified, open

| | Status |
|---|---|
| Accepted design (your #89 decisions) | Recorded in `decisions.md` and carried into the proposal |
| Implemented code | Chronology, temporal resolver, federation, recursive intents, #67–#79 fixes; all merged to `main` |
| Verified behaviour | Test suite on `main` (275 tests with this increment); validation gates VALID |
| Remaining gaps | #68 hosted boundary (owner Actions policy); #46, #48 and #50 open by decision; the bootstrap requirement stays `partial` until after commit (then moved to `implemented` with gate enforcement through its own reviewed transition) |

## Sequencing with the 2.1.0 self-migration

The self-model migration (increment B) is rehearsed on copies only. It is
integrated after this proposal is committed, so migrating the base does not
invalidate the proposal you are approving.

## Reverification against current `main` (9 December 2026)

Checked by merging this branch (`1c558f0`) onto `main` `a84347d`, which
contains the reviewed capacity fix `13f11014`, in a scratch worktree.
There were no conflicts. Each check ran with that merged tree's own
service code:

| Check | Result |
| --- | --- |
| Trusted transition (`python -m scl.governance --base main --candidate main+#91`) | ok, 0 findings |
| `./imk validate --strict`; `validate-framework.py` | VALID; 0 errors |
| Live base model revision | `ea35d4086e97303e862e32cfa5b1794f2d4f06d00a397bfaa10bf7828de2449c` (unchanged) |
| `validate_proposal` | revision `13352b691d773968beedc1d3e047c097432f98a0028b0b949547ed534df94e68`, valid, 0 findings, 80 changes, `proposed`, `approval_verified: false` |
| `preview_change` approval payload | proposal digest `251430a0289eb709e258564f056ea877b5b1b172a21247e35326b4d331332949`; **candidate revision `379429ff5cdee17128602ca85823fe7d3f244912d49a5ceebeb9b99884cc33b2`** |

**The expected candidate revision has changed.** The candidate table above
gives `f1621a5a…`, which was computed with the service before `13f11014`.
The current service produces `379429ff…` for the same proposal and base.
The proposal revision and base are unchanged, so the approval commands
above stay correct. After `commit_change`, expect `committed_revision`
`379429ff…`, not `f1621a5a…`.

If `main` moves again before approval, re-run `preview_change` with your
reviewer identity, and take the candidate revision from
`approval_payload.candidate_revision`.

Sequencing is unchanged: merge this PR, approve and commit the proposal from
`main`, then apply the separately rehearsed 2.1.0 self-migration
(`design-work/self-migration-89/REHEARSAL.md`) as its own
`migrate_metamodel` proposal against the new base.

No approval, receipt or signature was created in this reverification.
