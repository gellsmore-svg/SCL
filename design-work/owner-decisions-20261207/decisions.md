# Owner decisions, 7 December 2026

Recorded from gellsmore-svg/SCL#89 ("Owner-approved direction: integrate
evolved SCL model, self-migrate to 2.1 and prove release candidate"). The
owner accepted the recommendations for all nine items in
`design-work/OWNER-QUESTIONS.md`. This file is the citable source for model
changes that carry those decisions. It is not model approval: the exact
amended proposal still needs the owner's own `approve_change`, and release
publication is separate.

## Model proposal

Proceed with `proposal-5dbad8f809ee533e576b07d8`, incorporating these
decisions through the service, and return the exact final proposal for the
owner's own approval. After commit, move `requirement-bootstrap-empty-project`
from partial to implemented, with gate enforcement, through a reviewed
transition.

## Authoritative boundary

Restore the independent boundary (#68) with the narrowest permitted policy
for `.github/workflows/iomr-governance.yml` only, read-only permissions and
trusted base code. Close #68 only after a real positive reviewed transition
and negative controls pass at the protected boundary.

## Chronology journal for released projects

Keep the chronology journal for 2.0.0 and 2.1.0 projects as a storage
capability, with compatibility evidence and explicit gaps. Do not silently
change released metamodel semantics or fabricate pre-journal history.

## Temporal resolution requirement

Keep the stable id `requirement-realisation-pins`. Its descriptive name is
"Temporal resolution of coherent understanding". No compulsory pins;
historical identity is preserved.

## Open questions

- OQ-002: resolved as architectural ownership. The consumer owns the
  execution adapter; SCL supplies the criteria and evidence contract, with no
  general path finding. Specific adapter composition stays open only where
  genuinely material.
- OQ-004: resolved. Chronology-first temporal direction.
- OQ-003: candidate linkage principle retained, pending real relational and
  consumer evidence.
- OQ-005 and OQ-007: open, pending real consumer evidence for lossless
  epistemic dimensions and vocabulary.
- OQ-006: accepted: an omitted dimension is unrestricted, an explicit empty
  list matches nothing, null is invalid, dimensions combine with AND and
  values with OR, and closure is the default. Resolve once the exact
  acceptance evidence is verified.
- OQ-001: remains open. Distinguish a genuine violation from an
  unnecessarily restrictive constraint; no invented threshold.

## Issues

Keep #46, #48 and #50 open until their semantic acceptance evidence and
questions are resolved. Do not infer conformance from implementation or
structural validity.

## Relational Substrate

Prepare an RS-side migration proposal in the actual Relational Substrate
repository. Preserve authorial claims, the manuscript, source attribution
as distinct from grounds, epistemic kind and adoption, uncertainty,
chronology and existing branches. Use the authoritative Appendix E and the
current RS head. Do not invent grounds or dates, and do not approve or commit
RS canonical meaning on the owner's behalf. Coordinate #39 and RS PR #24.

## Merged branches

Delete only the listed merged feature branches, after verifying their
content is retained on main and nothing depends on them.
