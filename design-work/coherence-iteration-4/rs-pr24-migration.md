# Relational Substrate PR #24: candidate migration and author decisions

Slice D, second half (#39). **Nothing has been applied to the Relational
Substrate repository.** PR #24 (`review/p3-metamodel-proving-ground` at
`26e8ba2`) is unchanged, unmerged, and its manuscript and pending capture
proposals are untouched. Applying any of this needs the author: one
configuration edit, approval of a proposal under their own identity, and the
decisions below.

## What the iteration-4 SCL reports on PR #24 today

Read-only run of `validate_model` and `plan_metamodel_migration` against
the worktree, with no writes:

- `projection.missing`: `meta/iomr-model/metamodel.json` has no
  `semantic_projection`. With the shipped one added in a scratch copy, the
  model is otherwise structurally valid.
- All four pins (`b44a19a9…`, `d71d5498…`) are legacy snapshots (records
  only). Scoped reads through them now refuse with `revision.partial`
  instead of using live data. Classification groups scoped to those
  realisations are `classification.context` (unknown), not silently valid.
- `metadata.statement` equals `description` on all six Propositions, so
  removing it is safe.
- Every warrant's grounds are **the manuscript sentence that states the claim
  itself** (the anchor is the claim's own wording). That is attribution,
  not grounds. Examples: revelation grounded by the book's own sentence
  rather than Scripture; demonstration grounded by the sentence rather than
  the proof.
- Linkages need no merge. `linkage-levels` keeps its irreducible three-way
  meaning.

## Candidate change set

`rs-pr24-candidate-changes.json` holds six `update_record` changes, one per
Proposition, each with `foundation_change`. Each change:

- removes the redundant `metadata.statement`;
- maps the earlier epistemic shape to the uniform one, keeping
  `statement_type`, `adoption` and `applicability`, and preserving the role
  verbatim as `rs:<role>`;
- moves each self-citation into `attribution`;
- records each warrant that cited only that sentence as `unresolved`, with a
  rationale naming the kind originally claimed. Adoption is not changed.

Rehearsed in a scratch copy through the real service, under the reviewer
identity `scratch-rehearsal`, not the author. The steps: projection added;
proposal valid; committed; foundation revision `before f2ca916d…` and
`after b428f489…` minted; research deliberately re-pinned to `b428f489…`
(exact). Results:

- research: `get_record`, `find_records` and `get_trace` agree. The context is
  complete and all three cited manuscripts verify by SHA-256.
- book: still on the legacy pin, refuses with `revision.partial`. It does not
  fall back to live data.
- `validate_model` is ok. Classification has two remaining `classification.context`
  findings, both from book's legacy pin.

## Decisions needed from the author

1. **Projection.** Add `semantic_projection` to RS `metamodel.json`, copied
   from the shipped 2.1.0 schema. This is a reviewed configuration edit.
2. **Real grounds**, or confirm "unresolved" for now, for each claimed kind:
   - `proposition-created-world`: revelation. Which Scripture passages?
   - `proposition-admissibility`: demonstration. Where is the proof (a
     constraint-lab or gravity-time result, or an argument in the book)?
   - `proposition-coherence-not-truth`: contrary. What argument or source
     counts against it?
   - `proposition-relational-primacy` and `proposition-admissibility-created`:
     compatibility. With what, exactly?
   - `proposition-runtime-order`: already unresolved. Leave as is?
3. **Roles.** Keep source terms as `rs:<role>` (lossless, with spaces), or
   rename to slugs such as `rs:working-hypothesis`?
4. **Baselines.**
   - Which realisations move to the migrated revision? The rehearsal moved
     only research.
   - Should book move to `f2ca916d…`, the v2 snapshot of today's PR #24
     meaning? Or stay on its legacy pin and remain partial?
   - Should delivery and verification stay on `b44a19a9…`?
5. **Behavioural proof for RS.** `constraint-lab/tests/test_engine.py` is
   still not run. Which acceptance in the RS model should map to which
   executable check? SCL now has the pattern; see
   `slice-d-behaviour-evidence.md`.

After these decisions the change set can be completed and proposed in RS
through the service, then approved by the author. #39 stays open until both
proofs are reviewed.
