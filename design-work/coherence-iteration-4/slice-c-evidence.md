# Slice C evidence and open choices (OQ-003, OQ-005, OQ-007)

Candidate evidence from the fourth iteration. It does not close any question.
The register `meta/open-questions.md` is unchanged; updating it goes through
the service and a reviewed proposal. `proposal-5dbad8f809ee533e576b07d8`
already holds the candidate Decisions this slice implements.

## What is now implemented and tested

Tests: `tests/test_epistemic_linkage.py` (10, nine fail on the Slice A code),
plus updated expectations in `tests/test_foundations.py`.

OQ-005 / OQ-007 (#48):

- Stable dimensions: `statement_type` (now including `unknown`), `adoption`,
  `applicability`. Consumer vocabulary is a namespaced role
  (`rs:working-definition`, `delivery:assumption`) or a classification label,
  not a new universal value.
- One uniform `warrants` collection, each with kind, grounds, rationale and
  optional applicability and target.
- `attribution` keeps where a claim was asserted apart from its grounds. A
  positive warrant citing an attributed location is diagnosed.
- Worked examples, research and non-research: adopted hypothesis, working
  definition, methodological principle, mechanism candidate, rejected
  coherent claim, delivery assumption. Also a formal-model result and a
  created-order hypothesis as two linked claims with their own scope and
  adoption.
- The earlier shape migrates without loss through `epistemic_migration`.
- Meaning-bearing roles are part of the semantic revision and survive a
  historical read. Classification labels do not change a revision.

OQ-003 (#50):

- One linkage per unordered endpoint set in a governing context is the
  default. Duplicates are diagnosed on both linkages and merged by
  `linkage_migration`.
- Directed meanings in both directions share one linkage.
- The same pair in another context coexists, and distinct pairs in the same
  domains coexist.
- n-ary relations need three or more participants. A multi-endpoint linkage
  of pairwise relations is reducible.
- Domain endpoints need `domain_subject_reason`. Unowned endpoints are
  allowed and reported.
- Linkage relations and endpoint identities survive in foundation
  revisions. Impact follows linkage endpoints and warrant grounds.

## Choices that remain open for review

1. **Warrant `target`.** A warrant may name another claim it supports.
   Whether cross-claim warrants should instead be explicit relationships is
   undecided.
2. **Attribution-as-grounds rule.** Overlap is judged by same file plus
   anchor prefix. A semantic overlap with different anchors (two headings for
   one row) is not detected; the authoring skill and review cover it.
3. **`unknown` statement type.** It was added so unknown is representable. An
   alternative is omitting `statement_type`. Reviewers should choose one.
4. **Role namespaces.** Namespaces are free strings. Whether a project
   should declare its namespaces, as classification groups do, is open.
5. **Linkage context.** "Governed context" is read as the linkage's
   `metadata.authority`. Linkages with no authority share one empty context.
6. **Nearest entities.** Domain endpoints are diagnosed, but "nearest" is
   not computed. A linkage between a Model and a Requirement under it is not
   flagged.
7. **Impact direction.** A linkage depends on its endpoints, not the
   reverse. Whether a changed linkage should mark its endpoints' consumers
   affected is undecided.
8. **Relational Substrate PR #24.** It still uses the earlier epistemic
   shape and cites status rows as grounds. Its migration belongs to Slice D
   and needs the author's decisions on real grounds.
