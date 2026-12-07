# Step 4a evidence: product verification by date or export (#62, #51)

Candidate evidence for `requirement-historical-verification-evidence` and
`requirement-optional-validated-model-export`. It does not close #51 or #62
and is not model approval.

## What changed

- `export_model`: an optional validated portable JSON export of the whole
  model or one context, at current or a recorded date. It refuses invalid
  models and incomplete contexts. It is reproducible and does not write.
- `scl/baseline.py`: `verify_export` and `ExportedModel` for consumers with
  no project or Git.
- `tests/behaviour/run_verification.py`, the consumer-owned harness, takes
  `--root --realisation [--as-of]` or `--export`. It refuses an unresolved,
  incomplete or unverifiable context before running, and records the model
  identity it used. It knows one mapping kind; it is not a general
  execution engine.
- `tests/test_behavioural_verification.py` is rewritten from pins to dates.
  The implementations and the independent checker are unchanged from
  Slice D.

## Executed results (asserted by `tests/test_behavioural_verification.py`, 4 tests)

Delivery and verification reference the foundation without pins. Contract A
(maximum 100) is committed at 10:00 and contract B (maximum 120) at 11:00.
Verification's own workflow holds the date `2026-12-07T10:30:00Z`.

| Run | Criteria used | Implementation | Exit | Failing inputs |
|---|---|---|---|---|
| delivery, current, before B | transaction 2, max 100 | v1 (≤ 100) | 0 pass | none |
| delivery, current, before B | transaction 2, max 100 | off-by-one (< 100) | 1 fail | 100 (observed reject) |
| verification, as of 10:30 | transaction 2, max 100 | v1 | 0 pass | none |
| delivery, current, after B | transaction 3, max 120 | v1 | 1 fail | 119, 120 |
| delivery, current, after B | transaction 3, max 120 | v2 (≤ 120) | 0 pass | none |
| verification, as of 10:30, after B | transaction 2, max 100 | v1 | 0 pass; model identity and cases equal to the run before B | none |
| verification, as of 10:30, after B | transaction 2, max 100 | v2 | 1 fail | 101 |
| verification, as of 10:30, after an unrelated edit | same identity | v1 | 0 pass | none |
| export of verification's context as of 10:30, run in a separate directory after the project was deleted | export digest, transaction 2 | v1 / v2 | 0 pass / 1 fail | none / 101 |
| tampered export (maximum edited to 120) | refused | v2 | 3 unverified | not run |
| as of 08:00 (before recorded history) | refused | v1 | 3 unresolved | not run |
| as of 10:55 after the cited spec changed | refused | v1 | 3 incomplete (`source:spec`) | not run |
| unmapped requirement | none | v1 | 4 no-checker | not run |

Also asserted: contract B changes no reference, and `analyse_impact` marks
both consumers affected. Two identical export requests are byte-equal. A
whole-model export as of 10:30 verifies with no problems and holds
acceptance A. An export with a repeated record id fails verification even
with a recomputed digest. Exporting the incomplete context is
`export.incomplete`. Running the harness writes nothing.

Each evidence record holds the requirement, acceptance, mapping, SHA-256 of
implementation and checker, the invocation, each input's expected and
observed result, and either the project context (`time` with the actual
transaction and bound, identity, foundation digests, local revision,
completeness) or the export identity (digest, scope, time, interpretation).

Full suite: 205 tests pass. The two earlier pin-based behavioural tests are
replaced by these four.

## Not claimed

Structural validity and text retrieval are not product conformance. Only
the executed checker result is. No RS knowledge is tested with software
checks.
