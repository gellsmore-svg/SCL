# Slice D behavioural evidence (#51)

Executed behaviour against pinned contracts. This complements the marker check
in `tests/test_coherence_iteration.py`, which stays a retrieval regression. It is
not a general execution engine: the harness knows one mapping kind,
`integer-upper-bound`, and OQ-002 stays open.

## Parts and their identities

| File | Role | SHA-256 |
|---|---|---|
| `tests/behaviour/bounds_checker.py` | Independent checker: derives inputs from the bound, compares observed with expected | `a63036689c4b177e665452361de4006e3131ecad2516a93387ef8ecf390cd3b4` |
| `tests/behaviour/bounded_input_v1.py` | Implementation: compliant with contract A (≤ 100) | `0ab598b3f93b2556d9607dd400ec7c3211d67fd1567e41e1e00799874a68a480` |
| `tests/behaviour/bounded_input_off_by_one.py` | Implementation: deliberately nonconforming (rejects 100) | `7b3c36c46292993eb251ccc4aab260c45a5e1a751acf0bde14783ef2b5d71842` |
| `tests/behaviour/bounded_input_v2.py` | Implementation: compliant with contract B (≤ 120) | `291cd064aa515cea1448d636361e0be8b6b30d1e933deee84875fa1e91557d1e` |
| `tests/behaviour/run_verification.py` | Harness: scoped verified read, then checker, then evidence record | `7c6ff241efbc5419cb408d66044d6f7ffa46bc6bfb30c12fa141516a57cdcf41` |

The harness reads `requirement-input-bound` with `get_record(record_id,
realisation)`, so the bound comes from that realisation's verified pin and never
from the live record. The checker receives only `--maximum` and the
implementation path. Expected answers come from the contract; the implementation
only prints `accept` or `reject`.

## Contracts

- A: acceptance "Given an integer input, values up to and including 100 are accepted and 101 is rejected.", `verification`
  `{"check": "integer-upper-bound", "maximum": 100}`, revision `8ff3d219ce0a7cac892ab7199dd574aa47cb973b2ca5f6e2cb1d2f12ebe57c56`.
- B: the same requirement with maximum 120, revision `b16fcab7700d5abe616ee3e9cf1aaea038d53e60343f648226272916ed8e0e8b`.
  Publishing B rewrote no pin: `analyse_impact` listed delivery and verification as affected and
  `pins_rewritten` was false.

## Runs

Produced by the scenario in `tests/test_behavioural_verification.py`, run once with a
driver that recorded every harness invocation. Command per run:
`python tests/behaviour/run_verification.py --root <project> --realisation <r> --requirement requirement-input-bound --implementation <impl>`.
Revision and context identities are content digests of the fixture project. They
reproduce exactly from the same fixture and steps.

| # | Step | Realisation | Implementation | Revision | Max | Context | Observed | Exit |
|---|---|---|---|---|---|---|---|---|
| 1 | Contract A, compliant implementation | `realisation-delivery` | `bounded_input_v1.py` | 8ff3d219ce0a | 100 | 40b19e93bea0 | 99→accept, 100→accept, 101→reject, 1.5→reject | 0 pass |
| 2 | Contract A, deliberately nonconforming (off by one) | `realisation-delivery` | `bounded_input_off_by_one.py` | 8ff3d219ce0a | 100 | 40b19e93bea0 | 99→accept, 100→reject (expected accept), 101→reject, 1.5→reject | 1 fail |
| 3 | Verification baseline at A | `realisation-verification` | `bounded_input_v1.py` | 8ff3d219ce0a | 100 | be5c582d978c | 99→accept, 100→accept, 101→reject, 1.5→reject | 0 pass |
| 4 | Verification at A after contract B was published (old A reproducible) | `realisation-verification` | `bounded_input_v1.py` | 8ff3d219ce0a | 100 | be5c582d978c | 99→accept, 100→accept, 101→reject, 1.5→reject | 0 pass |
| 5 | Delivery re-pinned to B, implementation A (triage) | `realisation-delivery` | `bounded_input_v1.py` | b16fcab7700d | 120 | 37e39810b9df | 119→reject (expected accept), 120→reject (expected accept), 121→reject, 1.5→reject | 1 fail |
| 6 | Delivery at B, implementation B | `realisation-delivery` | `bounded_input_v2.py` | b16fcab7700d | 120 | 37e39810b9df | 119→accept, 120→accept, 121→reject, 1.5→reject | 0 pass |
| 7 | Verification still at A catches implementation B | `realisation-verification` | `bounded_input_v2.py` | 8ff3d219ce0a | 100 | be5c582d978c | 99→accept, 100→accept, 101→accept (expected reject), 1.5→reject | 1 fail |
| 8 | Verification at A after an unrelated research edit | `realisation-verification` | `bounded_input_v1.py` | 8ff3d219ce0a | 100 | be5c582d978c | 99→accept, 100→accept, 101→reject, 1.5→reject | 0 pass |
| 9 | Delivery at B, harness no-write check | `realisation-delivery` | `bounded_input_v2.py` | b16fcab7700d | 120 | 37e39810b9df | 119→accept, 120→accept, 121→reject, 1.5→reject | 0 pass |
| 10 | Requirement with no declared mapping | `realisation-delivery` | `bounded_input_v1.py` | 8ff3d219ce0a | — | 40b19e93bea0 | not run | 4 no-checker |
| 11 | Pin to an unavailable revision | `realisation-delivery` | `bounded_input_v1.py` | — | — | — | not run | 3 unresolved |

## What this shows

- **Controls.** A compliant and a deliberately nonconforming implementation
  give opposite results against the same pinned contract (runs 1 and 2). The
  failure is product behaviour, input 100 rejected, not a string mismatch.
- **Contract change detected.** After delivery re-pins to B, implementation A
  fails at 119 and 120, and implementation B passes (runs 5 and 6).
- **Old A reproducible.** Verification stayed on A. Before and after B was
  published it gives the same revision, context identity and observations
  (runs 3, 4 and 8).
- **Independent pins.** Verification at A rejects implementation B at 101
  (run 7), while delivery at B accepts it.
- **Unrelated change.** A research-local edit leaves verification's context
  identity and result unchanged (run 8).
- **No silent fallback.** An unavailable pin or an unmapped requirement does
  not run (runs 10 and 11, exits 4 and 3). The harness writes nothing.

## Limits

- One mapping kind only. A real product suite still needs an execution
  adapter, which is out of scope (OQ-002).
- `constraint-lab/tests/test_engine.py` in Relational Substrate was not run.
  #39 needs that consumer's own decision on what a pinned contract maps to.
- Re-pin triage is these runs plus `analyse_impact`. No automatic re-pin exists,
  and none should be added without review.
