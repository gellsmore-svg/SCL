# Questions for the owner

The single current list of decisions that are yours to make, after PRs
#63–#87. Each says what is being asked, where the evidence is and what
happens next. Answer by number in any issue, PR or message.

Earlier lists are history, not current:
`coherence-iteration-4/REVIEW-QUESTIONS.md` (superseded by the
chronology steer in `chronological-understanding/design-basis.md`) and
the "Owner decisions" sections of `chronological-understanding/REVIEW.md`
(resolved by #67, #68 and #69 except where repeated below).

## Approvals (only you can do these)

1. **Approve the SCL model proposal, or say what must change.**
   `proposal-5dbad8f809ee533e576b07d8` is valid and `proposed`, with 74
   changes. It holds:
   - the chronology-first correction (#62/#63) and the chronology
     consolidation amendment (#72);
   - recursive and federated intentionality (#64/#65);
   - the model updates from #68, #70 and #75–#79.

   Approve with your own `approve_change` identity; then `commit_change`.
   Until then the 2.1.0 candidate stays experimental. After commit, one
   follow-up is needed: `requirement-bootstrap-empty-project` moves from
   `partial` to `implemented` and joins the gate-enforced list.
   - Change history: the delta files in `chronological-understanding/`,
     `federated-recursive-intents/`, `question-register-scope/`,
     `proposal-coverage/`, `readiness-blockers/`, `generated-locations/`,
     `bootstrap/`, `export-safety/` and `boundary-ci/`.

2. **Allow the authoritative boundary workflow to run (#68).** It has not
   started since 6 December, because GitHub's default policy for public
   repositories blocks `pull_request_target`. In **Settings → Actions →
   Policies**:
   - allow `pull_request_target` for `.github/workflows/iomr-governance.yml`
     only;
   - confirm in policy insights that this was the blocking rule;
   - re-run the workflow on an open PR against `main`.

   Evidence: `boundary-ci/issue-68-evidence.md`. Should #68 close once a
   real run passes?

3. **Review the Tirzah product model.**
   `proposal-7eca459bd88e5bb430904a14` in gellsmore-svg/tirzah#88
   (`design-work/semantic-engine-iomr/MODELLING-REVIEW.md` there) is
   valid, traceable and not yet ready. The questions that most need you are:
   - **Tirzah OQ-006:** who grants access, mutation authority and the right
     to configure a semantic contract;
   - **Tirzah OQ-008:** whether the legacy and AI comparison belongs in
     product acceptance or in the #86 experiment.

## Design decisions still open

4. **Journal for 2.0.0 projects.** The history journal is written for
   every project, including 2.0.0 ones and SCL's own self-model, because
   it is storage, not record contract. Keep that, or write it only for
   2.1.0?

5. **`requirement-realisation-pins` keeps its id while its text now says
   no pin is required.** Keep the stable id (current choice), or retire it
   in favour of a same-type successor with a fitting name?

6. **Open questions with candidate directions.** OQ-002 (consumer-owned
   execution adapter) and OQ-004 (chronology as the temporal primitive)
   have candidate directions recorded in the proposal, and OQ-003, OQ-005
   and OQ-007 have candidate Decisions. Should any be marked resolved
   when you approve the proposal, or stay open?

## Issues

7. **#46, #48 and #50.** These are implemented through iteration 4 and
   the chronology work. Their questions (OQ-003, OQ-005, OQ-007) are still
   open by design. Close them now, or when those questions are resolved?

8. **#39: Relational Substrate proof.** The RS sample
   (`chronological-understanding/step-4b-rs-sample-evidence.md`) ran in a
   scratch copy only. Applying it in RS needs your own proposal and
   approval there. Real grounds for RS claims stay with RS. Should I
   prepare an RS-side proposal for you to review?
   - #40 (release) and #23 (attestation research) stay as they are unless
     you say otherwise.

## Housekeeping

9. **Merged branches.** These remain on GitHub after merging:
   - `feat/recursive-intents-64`, `feat/federated-intents-65`,
     `fix/chronology-cleanup-69`;
   - `fix/question-register-scope-76`, `feat/proposal-coverage-77`,
     `fix/readiness-blockers-78`, `feat/generated-locations-79`,
     `feat/bootstrap-75`;
   - `fix/export-safety-70`, `fix/boundary-integrity-68`,
     `chore/provenance-benchmark-67`.

   Delete them?
