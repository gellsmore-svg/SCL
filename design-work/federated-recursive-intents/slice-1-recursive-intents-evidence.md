# Slice 1 evidence: recursive intentionality (#64)

Candidate evidence for `requirement-refines-discipline-enforced` (as
amended) and `requirement-intent-recursive-outcome-coverage`. It does not
close #64 and is not model approval.

## Model first

`proposal-5dbad8f809ee533e576b07d8` was still open. Its complete change list
was amended through `update_proposal`, against model revision `ea35d408…`
and proposal revision `352dd351…`, with no concurrent change. The 41
chronology changes were kept, and the 28 delta changes below were appended.
Result: 69 changes, valid, still `proposed`. No approval was recorded.
Corrections to `iomr-change-delta.json`, written back to the file:

- `model-recursive-intent-refinement` and `model-federated-intent-resolution`
  gain `interaction: ["human-system"]`. Each involves the author and the IOMR
  model, and the issue comment asked for it.
- `requirement-solution-scope-trace-chain` said solution testing reads "a
  read-only pinned snapshot". The handoff named it for inspection. It now
  says "a read-only model selected by recorded date or a validated export".
  It stays `planned`, and its basis becomes `derived`, with the reason
  recorded. It does not revive mandatory pinning.

`requirement-refines-discipline-enforced` is amended by the delta, not
contradicted: 2.0.0 keeps two levels, and only the candidate lifts the limit
for Intent.

## What changed

- `model.structural_findings`, for 2.1.0 only:
  - Intent refinement has no depth limit.
  - `refines.cycle` reports self, mutual and longer cycles with their path,
    found iteratively.
  - Other types keep two levels.
  - An Intent is covered by a direct Outcome, by an active refining Intent,
    or by a declared gap (`metadata.gaps`).

  2.0.0 is unchanged.
- `scl/intents.py` and the read-only operation `get_intent_coverage`, with
  `intent`, `as_of`, `timezone` and paging. CLI and MCP get it from
  `OPERATIONS`.
- The schema's `refines` entry, the `get_metamodel` conventions,
  `docs/metamodel-2.1.0.md` ("Recursive intentionality") and the
  intent-modelling skill.

## Acceptance, test by test (`tests/test_recursive_intents.py`, 10 tests)

| Acceptance clause | Test |
|---|---|
| Four or more nested Intents; multi-parent Intent with one identity; descendant-only coverage without a redundant parent Outcome; direct and descendant coverage (`both`); a diamond's Outcome counted once | `test_deep_multi_parent_graph_is_valid_with_one_identity` (five levels and a diamond) |
| An uncovered leaf is invalid; a declared gap is discovery, representable but not product-ready, even when a sibling is covered; a standalone discovery Intent | `test_uncovered_leaf_is_invalid_and_a_declared_gap_is_discovery_not_readiness` |
| Self, mutual and five-long cycles rejected as `refines.cycle`, not as depth | `test_cycles_are_rejected_at_any_length` |
| Other layers keep two levels; vector Outcome refinement still rejected | `test_other_layers_keep_their_limits_and_vector_discipline` |
| No relationship duplication | `test_duplicate_refinement_is_not_a_second_relationship` (`rel.identity`) |
| Chronological graph with moved edges and retirement; a move that leaves a silent gap is rejected until the gap is declared | `test_coverage_reads_the_recorded_graph_after_moves_and_retirement` |
| Resource bounds are not validity: 40 levels × 2, every Intent refining both above (2^40 paths) | `test_a_deep_wide_graph_is_checked_without_walking_every_path` (21 ms) |
| CLI parity | `test_cli_matches_the_service` |
| 2.0.0 unchanged; framework self-model still valid | `ReleasedBehaviourTests` (2 tests) |

The seven behaviour tests fail on the code before this slice. The 2.0.0
regression tests pass on both, by design. Full suite: 216 tests pass with
`.[mcp,pq]`. `validate-framework.py` and `imk validate --strict` are valid,
and the SCL framework's own 2.0.0 coverage report shows all three Intents
covered directly and product-ready.

## Choices made

- A declared gap uses the existing `metadata.gaps` convention (with
  `partial`), not a new discovery primitive.
- An Intent with an active refining child is structurally covered, and each
  leaf is checked in its own right. Readiness (`product_ready`) is reported
  separately, never folded into validity.
- Only active (non-retired) Intents and edges count.
- Traceability means each covering Outcome reaches a Model that a
  Requirement specifies.

## Not covered here

Federation (#65, Slice 2). External contribution as coverage is excluded by
construction: only local `delivers` and `refines` are read.
