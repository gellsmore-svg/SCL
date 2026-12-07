# Slice 2 evidence: federated intents (#65)

Candidate evidence for `requirement-federated-logical-identity`,
`-consumer-owned-links`, `-collective-resolution`, `-dependency-impact` and
`-temporal-coherence`. It does not close #65 and is not model approval. The
model change is already in `proposal-5dbad8f809ee533e576b07d8` (69 changes,
valid, still proposed; see Slice 1).

## What changed

- `model_id` in `imk.json`. It is available as `Loaded.model_identity` and
  reported by `get_context`.
- `contributes_to` in 2.1.0 (`model.py`): an external `model::record`
  Intent to a local Intent, checked only locally. A local or own-model source,
  a non-Intent target and a missing `model_id` are rejected; duplicates are
  `rel.identity`. 2.0.0 has no such relationship.
- `scl/federation.py`:
  - the consumer-local catalogue (`federation.json`, local-folder providers);
  - a read-only provider reader that takes no lock, runs no recovery and
    writes nothing;
  - `resolve_collective` and `review_contributions`, both new read-only
    operations with CLI and MCP parity from `OPERATIONS`.
- In 2.1.0 a retired Intent needs no coverage. This corrects Slice 1's rule,
  and the retirement case here found it.
- Updated: the schema (`contributes_to`, a `federation` block), the
  `get_metamodel` conventions, `docs/metamodel-2.1.0.md` ("Federated
  intents") and the intent-modelling skill.

## Proving ground (`tests/federation_fixture.py`, `tests/test_federation.py`, 13 tests)

Four independently owned local models: alpha, beta, gamma and delta. None
uses Git, and every one uses the same local ids (`intent-core`, …). Alpha is
contributed to by beta and delta. Beta is contributed to by gamma and delta.
Gamma is contributed to by alpha. Each link is committed through its owner's
own service, so each model has its own chronology.

| Acceptance clause | Test |
|---|---|
| A→B→C and a shared D via two paths: D once, with both paths; four distinct qualified identities with one local id; derived reverse navigation; one owner per edge; contribution cycle terminates and is reported | `test_collective_view_deduplicates_the_diamond_and_terminates_the_cycle` |
| No supplier writes (byte fingerprints identical after current, dated and review runs; no lock file); suppliers valid alone with the consumer deleted | `test_suppliers_are_never_written_and_stand_alone` |
| Local validity independent of a missing supplier; collective view incomplete with `federation.missing` | `test_local_validity_is_independent_of_missing_suppliers` |
| Relocation is a catalogue change only; relationships byte-identical | `test_relocation_is_a_catalogue_change_only` |
| Wrong model identity (`identity-mismatch`), not in catalogue (`not-authorised`), access denied | `test_wrong_identity_unlisted_and_denied_sources_are_explicit` |
| Wrong endpoint kind (`type-mismatch`); retirement with successor, review required, no rebinding | `test_type_mismatch_and_retirement_are_reported_without_rebinding` |
| Unrelated supplier edit `unaffected` (with the count of other supplier transactions); material edit `affected` with changed fields and local dependants; supplier without history at link time `unknown`; explicit `since` | `test_review_separates_unrelated_and_material_supplier_changes` |
| As-of uses each source's own history with per-source resolved transactions; a consumer link removed later is still in the earlier view; a supplier change is not in the earlier view; no recorded history means `unavailable`, never current | `test_dated_collective_view_uses_each_source_history_and_never_falls_back` |
| Bounds truncate explicitly; bad bounds rejected | `test_bounds_truncate_explicitly` |
| Structural rules: local source, own-model source, non-Intent target, duplicate, missing `model_id` | `test_structural_rules_for_contributions` |
| A contribution is not local coverage | `test_contribution_is_not_local_coverage` |
| 2.0.0 has no `contributes_to` | `test_released_metamodel_has_no_contributions` |
| CLI parity | `test_cli_matches_the_service` |

12 of the 13 fail on the Slice 1 code. The 2.0.0 check passes on both, by
design. Full suite: 229 tests pass with `.[mcp,pq]`. `validate-framework.py`
and `imk validate --strict` are valid.

## Choices made (mechanics)

- The qualified id is a string, `model::record`. Every existing reader keeps
  string endpoints; `::` can occur in no record id.
- Access is bounded by the root consumer's catalogue, even when traversal
  reaches a supplier's own links.
- Recursion follows contributions to the reached Intent only, not every
  record in a supplier.
- "Then" for a review is the consumer's own recorded link time. No cache of
  observations is kept, so nothing can be mistaken for source history.
- A provider's current time names a transaction only when its current files
  match its last recorded state. Otherwise it says `unrecorded_changes`
  (see #69).

## Not done

- No remote adapter, registry or network provider; only local folders.
- No Abigail links and no supplier ids invented.
- Cross-model refinement and other endpoint types are not needed in this slice.
