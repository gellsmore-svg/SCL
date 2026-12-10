# Independent review of SCL PR #100 (governed projection patch)

10 December 2026. Opus 5.5, as an independent reviewer. This review does
not edit Codex's branch.

- **Reviewed:** PR head `48b9d740d44aeb97f4c12bf211d805348cd93b63`. The
  reference revision `bbc248bf` plus two later commits, one of which
  ("Preserve exact bytes of customised schema members") touches the bytes
  under review.
- **Base:** `main` `596e51f`.
- **Environment:** a clean clone, with a venv installed from the project's
  own `[mcp,pq]` extras so that ML-DSA signed replay runs.

## Regression results

| Suite | Result |
| --- | --- |
| Full SCL suite at `48b9d74` | **310 passed** (including all 7 `test_metamodel_projection_patch` tests) |
| Independent probes (`tests/test_opus_projection_patch_probes.py`) at `48b9d74` | 6 confirm behaviour, **2 fail** (D1, D2) |
| Probes plus the corrections on this branch | All 8 pass; full suite passes |

## Confirmed behaviour (verified independently, not taken from the PR)

| Concern | Evidence |
| --- | --- |
| Trusted replay rebuilds the base the same way as the service | `replay_chain` loads the copied base through `store.load()`, which sets `metamodel_bytes`. This was read in the code and exercised by the PR's signed test. |
| Resistance to unauthorised change | Probe 3: a hand edit **byte-identical** to the governed result, with no proposal or receipt, is rejected by `verify_transition`. |
| Atomicity and interrupted writes | Probe 6: a failure injected at **every** write position of the commit restores the exact snapshot and clears the journal. (The PR tests only the receipt position.) |
| Historical preservation | Probe 5: the amendment adds exactly one chronology entry, and record reads are unchanged across it. |
| Approval boundary against drift | Probe 7: if the shipped projection changes between review and commit, the commit is refused with nothing written (`candidate_sha256` binds the reviewed bytes). |
| Permitted scope | There is one allowlisted op, `add_shipped_semantic_projection`. It needs an absent member, rejects duplicate JSON members anywhere, binds exact base and candidate SHA-256 hashes and the sorted foundation scope, and must be the proposal's only change. |
| Pin spelling | Probe 4: `"Compatible"` is rejected by pin validation (`PIN_COMPATIBILITY = {exact, compatible}`), so a misspelling cannot pass. |
| Byte preservation | Probe 8: trailing whitespace after the closing brace is preserved, and the result is valid JSON. |

## Verified defects (reproducible; corrections on `opus/pr100-review`)

**D1. Mixed line endings.**
- **Problem:** patching a CRLF metamodel inserts the projection member with
  bare LF, giving 68 mixed lines in the fixture. Repositories in this
  family include `core.autocrlf=true` checkouts. Git normalisation would
  then change bytes that `base_sha256` and `candidate_sha256` bind, after
  review.
- **Correction:** insert the member using the file's own line terminator.
- **Test:** `test_probe_crlf_metamodel_gets_uniform_line_endings`.

**D2. Guidance that leads to a refusal.**
- **Problem:** with a present but unusable `semantic_projection` (for
  example `{}`), `validate_model` reports `projection.missing` and directs
  the owner to `plan_metamodel_migration`, whose patch then refuses
  because the member exists.
- **Correction:** report `projection.unusable`, which says plainly that
  the add-only patch cannot replace an existing member. The planner is not
  widened.
- **Test:** `test_probe_unusable_projection_is_not_sent_to_a_refusing_planner`.

## Architectural limitation with decisive consequence (owner and Codex decision; not changed)

**A1. The pin-preservation check cannot pass any pinned realisation that
has local records.**

`_check_pins` compares the whole `context_view` before and after the
patch. That view includes `local_revision` and `identity`, and
`_local_revision` deliberately hashes whole records without a projection
but projected fields with one ("over-reports change rather than hiding
it"). Adding a projection therefore always changes these two digests when
local records exist, even if nothing else changes.

- In PR #100's own refusal test, the views differ **only** in `identity`
  and `local_revision` (9 local records). The test title, "changes a
  verified exact pin context", describes a digest rebase, not a change of
  content.
- On the actual RS model (see the RS rehearsal), **all four** pinned
  realisations (1 compatible, 3 exact) differ only in those two digests.
  Each has 4 local records, with identical bodies, edges, pins, status and
  identifiers. The planner reports only the first refusal (the compatible
  pin on `realisation-book`), so fixing that pin alone would expose three
  more.
- **Consequence:** the governed route works only for realisations with no
  local records. It does not make the RS repair legitimate.

**Options, which are not for the reviewer to choose:**

1. Keep the conservative rule and require a separate, reviewed re-baseline
   of exact-pin identities. That re-baseline would carry before and after
   digests plus content-equality evidence.
2. Compare views with the projection-dependent digests excluded, while
   still refusing compatible pins.
3. Define pin identities independently of the projection in future.

Each changes what the governance guarantees, so it is for the owner and
Codex to decide.

## Potential weaknesses and architectural questions

- **Trust-root changes use ordinary single approval.** A metamodel
  amendment goes through the same `approve_change` as a record change. The
  optional ML-DSA signature is not *required* for trust-root changes.
  Should trust-root amendments require authenticated approval?
- **Foundation scope is an enumeration, not an assessment.** `foundations`
  records which Foundation identities exist. It does not show the reviewer
  how the projection affects each foundation's meaning.
- **Semantic preservation beyond structure.** The patch never rewrites
  records, but meaning-bearing classification now depends on the shipped
  projection's field lists. The PR's unclassified-field refusal covers
  extra fields. A projection that classifies an existing field as
  `operational` would silently drop it from semantic identity. That is
  consistent by design, but worth showing the reviewer in the preview.

## Reproduce

```sh
python -m venv v && v/bin/pip install -e ".[mcp,pq]"
cd tests && ../v/bin/python -m unittest test_metamodel_projection_patch test_opus_projection_patch_probes -v
python ../design-work/opus-review-pr100/rs_diagnose.py <rs-archive>   # read-only; see RS rehearsal
```
