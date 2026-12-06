# Open questions

This is the only independent list. Refer to a question by its ID.

## OQ-001

- ID: OQ-001
- Question: Where is the line between a constraint that blocks a real violation and a constraint that rejects a novel conforming solution?
- Context: outcome-constraints-reliable-not-restrictive is a vector judgement. The interpreter checks explicit boundaries only. No numeric threshold is stated.
- Raised by: maintainer
- Date raised: 2026-10-23
- Status: open
- Risk Level: High
- Owner: maintainer
- Blocks: model-interpreter-contract
- Resolution: unresolved
- Evidence: spec:docs/IOMR-developer-narrative.md#Slice 10 — The constraint language bounds solutions without restricting them

## OQ-002

- ID: OQ-002
- Question: What are the level-1 composition rules for an execution adapter, given that level-2 path finding is forbidden?
- Context: requirement-execution-adapter-deterministic names level 0 for v1 and level 1 as the growth path. The composition rules are not specified.
- Raised by: maintainer
- Date raised: 2026-10-23
- Status: open
- Risk Level: Medium
- Owner: maintainer
- Blocks: model-execution-adapter
- Resolution: unresolved
- Evidence: spec:docs/IOMR-developer-narrative.md#Slice 11 — A repo verifies against the authoritative model without forking the truth

## OQ-003

- ID: OQ-003
- Question: What identity, direction and cardinality should a linkage have, and how should an irreducible proposition over more than two domains be represented?
- Context: The design basis leaves the uniqueness key, directionality, cardinality and n-ary representation unsettled. The experiment allows one linkage to hold several relation meanings and an endpoint list, and fixtures exercise one linkage per domain pair without enforcing that globally.
- Raised by: implementation agent
- Date raised: 2026-12-06
- Status: open
- Risk Level: High
- Owner: maintainer
- Blocks: model-domain-linkage
- Resolution: unresolved
- Evidence: coherent-foundations-20261206:design-work/coherent-foundations/design-basis.md#Domains and linkage

## OQ-004

- ID: OQ-004
- Question: What foundation and realisation topology and revision-pin contract should be authoritative, given that one global hierarchy is not assumed?
- Context: The experiment treats foundations and realisations as explicit contexts. A realisation references a foundation revision rather than copying records. Local edits cannot rewrite foundation identities. Exact topology and pin shape remain for review.
- Raised by: implementation agent
- Date raised: 2026-12-06
- Status: open
- Risk Level: High
- Owner: maintainer
- Blocks: model-shared-foundation
- Resolution: unresolved
- Evidence: coherent-foundations-20261206:design-work/coherent-foundations/design-basis.md#Foundation and realisations

## OQ-005

- ID: OQ-005
- Question: Which statement types, warrant kinds and adoption statuses apply, to which records, with what multiplicity, and may a consumer extend that vocabulary?
- Context: The experiment uses one optional epistemic object, orthogonal to basis, lifecycle and approval, and does not require it on requirements. Vocabulary, applicability, multiplicity and extensibility are not settled.
- Raised by: implementation agent
- Date raised: 2026-12-06
- Status: open
- Risk Level: Medium
- Owner: maintainer
- Blocks: model-epistemic-integrity
- Resolution: unresolved
- Evidence: coherent-foundations-20261206:design-work/coherent-foundations/design-basis.md#Epistemic governance

## OQ-006

- ID: OQ-006
- Question: What does an explicit empty label-group scope mean, as distinct from an omitted scope dimension?
- Context: The experiment treats an omitted dimension as unrestricted and an explicit empty list as matching nothing. That empty-scope behaviour is an assumption until review.
- Raised by: implementation agent
- Date raised: 2026-12-06
- Status: open
- Risk Level: Medium
- Owner: maintainer
- Blocks: model-consumer-classification
- Resolution: unresolved
- Evidence: coherent-foundations-20261206:design-work/coherent-foundations/design-basis.md#Consumer classification

## OQ-007

- ID: OQ-007
- Question: Can a consumer status label such as working definition, scriptural constraint, or a split mathematical result and hypothesis be stored without loss?
- Context: Relational Substrate review/p3-metamodel-proving-ground at dd6ee86 records the loss as OQ-001. Working definition was stored as definition, unresolved, and provisional. The admissibility row used demonstration for the manuscript label plus an unresolved warrant. The three-level sentence says ontology and the consumer domain is named metaphysics. OQ-005 stays open.
- Raised by: implementation agent
- Date raised: 2026-12-06
- Status: open
- Risk Level: High
- Owner: maintainer
- Blocks: model-epistemic-integrity
- Resolution: unresolved
- Evidence: Relational Substrate PR 24 commit dd6ee86 question OQ-001, https://github.com/gellsmore-svg/Relational-Substrate/pull/24
