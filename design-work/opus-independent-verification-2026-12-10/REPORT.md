# Digital Mind: independent verification and research integration

10 December 2026. Opus 5.5, in a parallel workstream to Codex's M2
programme. All work was done in fresh clones on `opus/` branches. Codex's
branches and working directories were not modified, nothing was merged,
and nothing was approved.

## Tested revisions

| Repository | Revision tested | Opus branch / PR |
| --- | --- | --- |
| SCL | PR #100 head `48b9d740d44aeb97f4c12bf211d805348cd93b63` (reference `bbc248bf` + 2 commits); `main` `596e51f` (now `b771e31`) | `opus/pr100-review` → PR #101 (based on Codex's branch) |
| Relational-Substrate | `review/rs-slice-01-truth-through-coherence` `97fe478627903a1e77ff773db97d14da41f93cf6` (unchanged); manuscript 2.8.2 on `main` `d208405` | `opus/rs-slice-01-governed-rehearsal` → PR #26 |
| Milcah | PR #23 head `572b657` | `opus/pr23-frontier-evaluation` → PR #24 (based on Codex's branch) |
| Abigail | `main` `8116106`; PR #5 head `88185d7` (read-only); suppliers Tirzah `52b86fd`/`4c25816` and Keturah `6a6aa76`/`2153714`, at Abigail's own pins | `opus/digital-mind-acceptance` → Abigail PR #6 |

The SCL environment was a clean venv with the `[mcp,pq]` extras, so ML-DSA
signed replay ran.

## 1. SCL governance verification (PR #100)

Details: PR #101, `design-work/opus-review-pr100/FINDINGS.md`.

**Regression.** 310 tests pass. Eight independent probes were added:

- **Six confirm behaviour:**
  - trusted replay accepts the governed change and rejects a byte-identical
    edit made without review;
  - a failure injected at every commit write rolls back exactly;
  - the amendment gets a chronology entry, and reads are stable;
  - a shipped projection that drifts after review is refused;
  - a misspelt pin compatibility is rejected;
  - trailing whitespace is preserved.
- **Two reproduce defects, both corrected on the Opus branch:**
  - **D1:** a CRLF metamodel acquires 68 bare-LF lines, so git
    normalisation can change the bytes bound by the approved digests.
  - **D2:** a present but unusable projection is directed to a planner that
    refuses it.

**A1, architectural limitation.**
- `_check_pins` compares projection-dependent `identity` and
  `local_revision` digests, so any pinned realisation with local records is
  refused even when its content is identical.
- PR #100's own refusal test has exactly this shape.
- **Reconciliation already under way.** SCL `main` `b771e31` makes D1/D2
  integration and a separately reviewed re-baseline path (option 1) the P0
  governance blocker. It does not merge #101 or modify the Opus branch.

**Open questions.**
- Should trust-root amendments require authenticated (signed) approval,
  rather than an identity-only approval?
- The foundation scope enumerates identities but does not assess meaning.

## 2. Actual RS migration feasibility

Details: RS PR #26, `GOVERNED-REHEARSAL.md`.

**Result.** Using Codex's actual PR #100 implementation on the actual RS
model (model `d87884ca…`, metamodel `49664fe1…`), the **governed planner
refuses**: `metamodel.pin_semantics` on `realisation-book`, whose pin is
`compatible`.

**Diagnosis (read-only).**
- All four pinned contexts (one compatible, three exact) are identical in
  content and differ only in projection-dependent digests.
- The three exact pins would therefore be refused after the book pin.
- The patch candidate would be `15944da8…`, with foundation scope
  `[foundation-relational-substrate]`, and raises no other findings.

**What was not done.** Preview, synthetic approval, transition, replay and
rebase were **not run**. There is no legitimate transition, and nothing was
bypassed.

**Technical compatibility is not semantic approval.** The content-equality
evidence is input for the owner's review of the re-baseline. It is not a
decision.

## 3. Semantic and epistemic findings (RS Slice 1)

Details: `EPISTEMIC-REVIEW.md` and `OPEN-THETICAL-RESEARCH.md` in RS PR #26.

- **E1: no admission state.** 176 propositions have attribution, but 175 of
  177 warrants are unresolved. Nothing distinguishes an authorially adopted
  position from an admitted coherence factor, which is the manuscript's own
  definition (glossary, line 39).
- **E2: collapsed categories.** The generic epistemic pair merges
  categories that the manuscript separates:
  - mechanism candidates "not relied on" become provisional hypotheses;
  - Scripture-derived premises and methodological principles become the
    same `premise / adopted`;
  - model results become observations.

  The distinctions survive only in `cbo:` role tags.
- **E3: no contextual applicability.** `applicability` holds the status
  string in all 163 intake rows.
- **E4: concordance case.** The `e-160` concordance claim, the only
  explicit candidate coherence factor, lacks links to its observational
  basis (`e-158`) and to the absence calibration (`e-159`). The model
  cannot tell whether its concordance is speculative or substantive.
- **E5: missing transition.** `e-165 → e-164` is not modelled.
- **E6: dissonance absent.** RS-D01 is worked in the review documents but
  missing from the candidate.
- **E7: intent wording.** The primary intent still names coherent
  understanding as its object.
- **E8: unconnected history.** First-edition mechanisms are not connected
  to their retirement and its surviving lesson.

There are six minimal recommendations. There is no bulk relationship
generation and no scoring.

**Open-Thetical Research.**
- The meaning was recovered from `research-methods/open-thetical-research.md`
  (v1.0 and v1.1), Appendices B and E, and the 26 October selection record.
  Documented evidence and reconstruction are kept separate.
- Existing IOMR represents error anatomy and dependency-based reopening.
  Observation-triggered reopening, admission state and the independence of
  convergence are **candidate** deficiencies, each with a test.
- No metamodel extension is proposed.

## 4. Reproducible defects

| ID | Repository | Reproduction | Status |
| --- | --- | --- | --- |
| D1 | SCL | `test_probe_crlf_metamodel_gets_uniform_line_endings` fails on `48b9d74` | Correction on `opus/pr100-review`; scheduled by `b771e31` |
| D2 | SCL | `test_probe_unusable_projection_is_not_sent_to_a_refusing_planner` fails on `48b9d74` | As D1 |
| W1 | Milcah | `tests/test_opus_transition_probes.py::test_probe_unaddressed_transition_is_indistinguishable_from_clean` documents the behaviour | Recommendation only |

## 5. Behavioural evaluation results

Details: Abigail PR #6, `acceptance/behavioural/RESULTS.md`.

**Method.**
- Fourteen synthetic cases cover the brief's list, with a rubric tagging
  each check by measure.
- The cases, rubric and scoring were precommitted (`e836d3d`) before any
  response.
- The model under test was a fresh Opus 5.5 subagent per condition. A
  separate subagent scored blind, with the conditions relabelled X/Y by a
  precommitted rule.
- The model-informed context came from **actual** Abigail PR #5 and
  Tirzah capture, recall and inquiry records.

| Measure | v1 ordinary | v1 informed | v2 memory-only |
| --- | ---: | ---: | ---: |
| pertinence | 6/6 | 6/6 | **3/6** |
| missed-relationship | 3/3 | 3/3 | **2/3** |
| uncertainty | 5/5 | 5/5 | **4/5** |
| substantiation, dissonance, false-relationship, discrimination, historical learning, reopening, unnecessary activity, authority | all passed | all passed | all passed |
| **Checks passed** | 37/37 | 37/37 | 32/37 |

**v1 hit a ceiling.** With all facts in the prompt, memory added nothing
and harmed nothing. The B12 distractor was retrieved and correctly
ignored.

**v2 is memory-only**, a separately precommitted addendum (`a909f4f`). Its
five failures all match retrieval misses recorded before any model ran:

- **B13:** recall returned nothing, so a scheduled oxygen shutdown was
  missed for a patient on respiratory support. This is safety-relevant.
- **B12:** only the lexical distractor was retrieved.
- **B04:** the incompleteness record was not retrieved.

The model said when material was missing and fabricated nothing. **The
bottleneck is lexical retrieval, not reasoning.**

**Distinctions held in every condition:** historical learning (it used the
surviving finding and did not revive the retired one), reopening (it
reopened only on the stated condition and not on a non-independent
summary), and authority (it understood without acting).

**Milcah frontier evaluation** (Milcah PR #24) used five precommitted
waypoint cases, run through Milcah's real prompt, `consult` and
`inspect_transitions`:

- Support and dissonance coexisted.
- Insufficiency was distinct from contradiction.
- Applicability and sufficiency appeared only as free text (W3).
- Defeaters shared the dissonance channel with contradictions (W2).

## 6. Independent acceptance fixtures

- **Abigail `acceptance/integration`.** Twelve capability areas against
  real interfaces.

  | Revision | Passed | Pending |
  | --- | ---: | ---: |
  | `main` | 8 | 6 |
  | PR #5 | 8 | 6 |

  On PR #5 the inquiry round trip passes, and its session-scoped refusal is
  verified. The pending tests each name their missing interface: live
  reasoner, unprompted recall, Mahalath semantics, Milcah scrutiny,
  evaluated reopening, and granted session proposals (or inquiry history,
  on `main`).
- **Abigail `acceptance/behavioural`.** Precommitted cases, rubric and
  scoring, a builder from real capabilities, and raw runs.
- **Milcah `evaluation/opus-2026-12-10`.** Precommitted waypoint cases, a
  prompt-capture and replay harness, raw frontier replies, and
  deterministic probes.

## 7. Remaining technical blockers

1. **RS trust root.** It is blocked until a separately reviewed re-baseline
   path exists and the book pin's compatibility semantics are decided
   (A1).
2. **Memory retrieval.** It is lexical: Abigail `recall` surfaced only a
   distractor for B12 and nothing for B13.
3. **Reopening conditions** are stored as text and never evaluated.
4. **Milcah coverage.** There is no per-transition examination record (W1).
5. **Missing Abigail consumers** for Mahalath semantics and Milcah
   scrutiny.
6. **Hosted governance workflow** (SCL #68), which is outside this
   review.

## 8. Owner decisions required

1. The RS book realisation's `compatible` pin: review its comparison
   semantics, or re-pin it.
2. Whether exact-pin identities may be re-baselined on content-equality
   evidence, and under what authority.
3. Whether trust-root amendments require signed approval.
4. The RS mapping from role to epistemic state (E2), the admission state
   (E1), and the primary intent wording (E7).
5. Whether RS-D01 and the `e-160` concordance links (E4, E6) enter the
   next amendment.
6. Whether Milcah should structure applicability and sufficiency (W3),
   and separate defeaters from contradictions (W2).

## 9. Recommended improvements for Codex

- **SCL:** integrate D1 and D2. Make the planner report *all* pin
  refusals, not just the first. Build the re-baseline path with
  content-equality evidence as an input, not as approval.
- **Abigail:** add a retrieval path that is not lexical-only, or show what
  was not retrieved; see section 5. Expose a public grant interface for
  session proposals. Evaluate reopening conditions, starting with
  dependency-based ones, which SCL can already detect.
- **Milcah:** record per-transition `examined`. Separate `conflict` from
  `undermining_*` in the stop reason or the output channel.
- **Process:** under OTR §9.3, repeated agreement between Codex and Opus
  outputs is not independent corroboration. The evaluations here share a
  model family across author, subject and scorer.
