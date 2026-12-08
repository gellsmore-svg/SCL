# SCL self-migration 2.0.0 → 2.1.0: rehearsal evidence (#89 B)

Rehearsed on isolated copies of `main` at 1c76e0b (model revision `ea35d408…`).
Nothing canonical was written. The real migration is a proposal you approve.

## What was found
1. **No governed route existed.** `plan_metamodel_migration` said a person edits
   `imk.json` and `metamodel.json` by hand. That edit loses nothing and passes
   `validate-framework.py` and `imk validate --strict`, but the trusted boundary
   rejects it: `governance.unsigned`. That is correct, since nobody reviewed it.
2. **Fix:** a `migrate_metamodel` proposal change. The planner returns it as
   `migration_change`.

## Governed migration measured (`governed_migration.py`, `observe.py`)

| Observed | Before (2.0.0) | After (governed 2.1.0) |
|---|---|---|
| Records / relationships | 134 / 172 | 134 / 172, **0 records changed** |
| Provenance, sources, questions | — | identical digests |
| Generated docs, export, coverage, classification | clean | identical |
| Deep-record history (5 records, 2 events each) | inline only | identical, now journal-recorded |
| `metamodel.json` | shipped 2.0.0 | **byte-identical** to shipped 2.1.0 |
| `imk.json` | no `model_id` | `metamodelVersion 2.1.0`, `model_id scl` |
| Journal | none | 1 transaction, verified |
| Trusted replay (`verify_transition`) | — | **accepted** |
| Model revision | `ea35d408…` | `fdd46fbd…` (same result as the hand edit) |

`model_id` `scl` is unused by the local consumers (abigail, deborah, keturah,
mahalath, milcah, tirzah-semantic-engine).

## Other checks
- **Pending proposal-5dbad8f… (80 changes, #91 tree):** `revision.conflict` after
  migration; after `update_proposal` against the migrated base it is **valid**.
- **First write after migration:** inline provenance keeps the latest event;
  `get_history` returns both earlier events as `prior_authoring`. Nothing is lost.
- **Downgrade then write:** history still complete through `get_history`. Caveat:
  2.0.0 tooling that reads only inline provenance will not see pre-2.1.0 events.
  The planner now says so.
- Refusals, round trip, interruption: `tests/test_metamodel_migration.py`.

## Recommended sequence
1. Merge the `migrate_metamodel` PR. Trusted replay runs with **trusted** code, so
   the boundary only accepts a migration once this op is on the protected base.
2. Approve and commit proposal-5dbad8f… at 2.0.0 as already prepared (#91). This
   avoids re-reviewing 80 changes.
3. Then propose the plan's `migration_change` with `model_id: "scl"`, review it,
   and commit. One configuration-only proposal.

Doing 3 before 2 also works, but the 80-change proposal must then be rebased and
reviewed again, with a new revision and approval command.

## Reproduce
```
python -I observe.py <copy> before.json
python -I governed_migration.py <scl-code-root> <pristine-copy> <work-dir>
python -I observe.py <work-dir> after.json
```
