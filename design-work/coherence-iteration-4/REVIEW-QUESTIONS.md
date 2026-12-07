# Fourth coherence iteration: questions for review

> **Superseded.** These questions assumed pins; the chronology steer (#62/#63) answered or replaced them. The current list is [`../OWNER-QUESTIONS.md`](../OWNER-QUESTIONS.md).

These are all open questions from Slices A–D (PRs #58, #59, #60 and the Slice D
PR), in one place. Each names where its evidence is. None is answered by green
CI. Answer in the PR or by commenting on the linked issue.

## Governance

1. **Model approval.** `proposal-5dbad8f809ee533e576b07d8` (25 changes,
   including the candidate Decisions for OQ-003 to OQ-007) still validates
   and is still `proposed`. Approve it with your own `approve_change`, or say
   what must change. The code stays experimental until then.
2. **Merge order.** The PRs are stacked: #58 (B), then #59 (A), then #60 (C),
   then the Slice D PR. Merge them in that order, or ask for a squash.
3. **Issues.** #54 can close when #58 merges. Should #46, #47, #48, #49, #50
   and #51 close on merge, or stay open until the open questions below are
   decided? #39 and #40 stay open either way.

## Behaviour changes to confirm

4. **Membership (#58).** Realisation membership now follows the live local
   baseline. A local record that moves to another realisation leaves the
   context, and a new local record joins it at once.
5. **Impact (#59).** A record's meaning is its own body plus the edges
   leaving it. Another record gaining a `depends_on` into it no longer marks
   pins affected.
6. **Impact (#60).** Impact now follows warrant grounds and targets, and
   linkage endpoints. Attribution is excluded.
7. **Linkages (#60).** One linkage per endpoint pair is now the default, not
   opt-in. `linkagePairCheck` has no effect.
8. **Historical record shape (#59).** Pinned records keep the live shape,
   with semantic metadata under `metadata`, not the old flat projection.

## Slice A: projection and revisions (`../../docs/metamodel-2.1.0.md`)

9. **Operational fields.** The projection treats `project`, `order`,
   `sliceTitle`, `basis`, `provenance`, `inference`, `gaps` and
   `captured_from` as operational. It treats `category`, `measurement`,
   `evaluation` and `businessConsequence` as semantic. Is each placement
   right?
10. **Unchanged foundations.** A foundation that never changed has its
    revision minted only when a commit pins that digest. Should it be minted
    eagerly instead?
11. **Source changes.** A cited source that changed leaves the record
    readable but the context incomplete. Should it refuse instead?

## Slice C: open choices (`slice-c-evidence.md`)

12. **Cross-claim warrants.** Should a warrant `target` (support for another
    claim) be an explicit relationship instead?
13. **Attribution overlap.** Overlap between attribution and grounds is
    judged by the same file plus an anchor prefix. Is that enough, given that
    review covers semantic overlap?
14. **Unknown claim kind.** Use the `unknown` statement type, or omit
    `statement_type`?
15. **Role namespaces.** Should a project declare its role namespaces, as
    classification groups are declared?
16. **Linkage context.** The "governed context" of a linkage is its
    `metadata.authority`. Linkages without authority share one context. Is
    that right?
17. **Nearest entities.** Diagnose only Domain endpoints, or also endpoints
    that are not the nearest entities?
18. **Changed linkages.** Should a changed linkage mark its endpoints'
    consumers affected?

## Slice D: behavioural proof (`slice-d-behaviour-evidence.md`)

19. **Check kinds.** The harness knows one mapping kind,
    `integer-upper-bound`. Is a registry of checker kinds the right next step
    toward OQ-002, or should each consumer own its harness?

## Relational Substrate PR #24 (`rs-pr24-migration.md`)

Nothing has been applied to RS. The candidate change set is
`rs-pr24-candidate-changes.json`, rehearsed only in a scratch copy.

20. **Projection.** Add `semantic_projection` to RS
    `meta/iomr-model/metamodel.json`, copied from the shipped 2.1.0 schema.
    This is a configuration edit for you to review.
21. **Real grounds.** Every current warrant cites the manuscript sentence
    that states the claim itself. Supply real grounds, or confirm
    `unresolved` for now:
    - `proposition-created-world`, revelation: which Scripture passages?
    - `proposition-admissibility`, demonstration: where is the proof?
    - `proposition-coherence-not-truth`, contrary: what argument or source
      counts against it?
    - `proposition-relational-primacy` and
      `proposition-admissibility-created`, compatibility: compatible with
      what?
    - `proposition-runtime-order`: already unresolved. Keep it so?
22. **Role names.** Keep source terms verbatim as `rs:<role>`, or rename to
    slugs?
23. **Baselines.**
    - Which realisations move to the migrated revision? The rehearsal moved
      only research.
    - Should book move to the v2 snapshot of today's PR #24 meaning
      (`f2ca916d…`), or stay on its legacy pin and refuse scoped reads?
    - Should delivery and verification stay on `b44a19a9…`?
24. **RS behavioural check.** Which acceptance in the RS model should map to
    which executable check in `constraint-lab/tests/test_engine.py`?
