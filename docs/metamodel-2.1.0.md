# Metamodel 2.1.0 candidate

`iomr-evolved` 2.1.0 is an additive experimental candidate. It is not a release
approval, and it does not change the framework self-model. A project stays on
2.0.0 until both `imk.json` and that project's `metamodel.json` say
`iomr-evolved` 2.1.0. Historical kits under `releases/` and
`release-candidates/v0.4.0` stay frozen.

The schema file is `src/schemas/iomr-metamodel-2.1.0.json`. The service accepts
the pairs `iomr-evolved` 2.0.0 and `iomr-evolved` 2.1.0. Any other pair fails
with `metamodel.identity`.

## What 2.0.0 still does

The chain remains Intent → Outcome → Model → Requirement. Actor, System,
Policy, Decision and Project keep their meanings. Participants, evidence,
basis, status, refinement depth and trace-to-intent rules are unchanged.
2.0.0 projects reject Foundation, Realisation, Domain and Linkage, and they
reject `references` and `owned_by`. Same-type names still collide on 2.0.0.
`get_metamodel` on a 2.0.0 project has no `experimental` field.

## What 2.1.0 adds

New records sit outside the chain. They need `metadata.basis`. They do not
need evidence, and they do not trace to an Intent.

| Type | Id prefix | Role |
|---|---|---|
| Foundation | `foundation-` | Shared context other records may address |
| Realisation | `realisation-` | A purpose-specific use of that context |
| Domain | `domain-` | An organisational working context |
| Linkage | `linkage-` | An explicit surface between domains |

`references` goes from Realisation to Foundation and carries `pin` with exactly
`revision` (non-empty string) and `compatibility` (`exact` or `compatible`).
`owned_by` goes from a member record to one Domain. Foundation, Realisation,
Domain and Linkage are not members. Zero `owned_by` links means the record is
shared and domain-independent.

Optional `metadata.authority` has exactly `context` and `kind`. `kind` is
`foundation` or `realisation`, and `context` must be an existing record of
that type. Omitted authority is allowed.

Optional `metadata.epistemic` has exactly `statement_type`, `warrant` and
`adoption`. It is checked only when present on a 2.1.0 project. Requirements
do not need it. The validator does not change adoption, status or basis.

Statement types: premise, observation, definition, inference, hypothesis.
Adoption: adopted, provisional, undetermined, rejected.
Warrant kind: empirical, deduction, revelation, demonstration, coherence,
compatibility, unresolved.
`warrant.grounds` is a list of record ids or `alias:path#anchor` citations.
Empirical, deduction, revelation, demonstration and coherence need at least
one ground. Compatibility and unresolved may be empty.

## Identity, isolation and impact

One id remains one record. A second add of that id is `record.id-prefix`.
On 2.1.0, the same type and name collide at apply time only inside one
authority context. A cross-context name is allowed and is reported as
`identity.duplicate` unless the non-foundation record sets
`metadata.distinct_meaning` to true and `distinct_reason` to at least 20
characters.

A change that rewrites foundation-governed meaning must set
`foundation_change` to true. The flag is a marker inside the proposal. It
does not approve the proposal, and a commit without `approve_change` still returns
`approval.required`. A detached ML-DSA signature is optional and is required only
when the host set `SCL_ALLOWED_SIGNERS` outside the checkout. A record is foundation-governed when its type is
Foundation, its authority kind is `foundation`, or its authority context is a
Foundation. The marker is required for add, update and retire of such a
record, and for a patch that moves a record into or out of foundation
authority. It is also required for adding or removing a relationship whose
source is foundation-governed, and for an incoming relationship that changes
foundation meaning. A realisation `depends_on` or `references` a foundation
record does not require the marker. The flag still does not approve the proposal.

`analyse_impact(record_id, change_kind)` returns `affected`, `invalid` and
`unknown` ids, plus `affected_domains`, `unaffected_domains` and
`unknown_domains`. `pins_rewritten` is false. A domain that owns an affected
record is never listed as unaffected. Calling the change `internal` does not
clear explicit dependants.

- `internal` and `contract`: transitive incoming `depends_on`. A cycle is
  reported and does not loop. A `depends_on` edge that does not connect two
  records is `invalid` when it touches this closure.
- `revision`: those dependants, plus realisations whose pin is `exact`.
  A `compatible` pin is `unknown`. This report does not decide compatibility.
  Pins are not rewritten.
- A duplicate record id, or a record or relationship that is not an object,
  leaves `unaffected_domains` empty. The remaining domains are `unknown`.

`validate_scopes` returns every domain scope, every linkage scope, global
findings that have no record, and the model scope. Relationship findings are
mapped through the relationship's endpoints to the owning domain or linkage.
`validate_model` with `domain:<id>` or `linkage:<id>` raises only for that
scope. Linkage findings stay out of domain scopes.

## Classification

Labels live in a consumer file, default `classification.json`, or a JSON
file under `classification/` named by `imk.json` key `classification`.
`..`, symlinks, and any path that resolves to evidence, canonical nodes,
generated documents, configuration, service state, git metadata or trusted
code are rejected. The file is outside the model snapshot. Editing it does
not change `model_revision` and does not require model approval. A label is
not an authorisation decision. `validate_classification` reports its result
separately from model validity and includes the model revision it used.

The document has exactly `groups` and `assignments`. A group id is
`namespace.name`. Scope keys `entity_types`, `domains` and `realisations`
are optional. An omitted dimension is unrestricted. An explicit empty list
matches nothing. Null is an error and is not coerced. Present dimensions
combine with AND. Values inside one dimension combine with OR.

`min` and `max` are integers, `0 <= min <= max <= 32`. Cardinality 0 is
`min` 0, `max` 0 and an empty label list. `min` cannot exceed the number of
distinct labels. A group with `min` greater than 0 must assign that many
labels on every record in scope, including a record with no assignment.
`min` 0 permits omission. An invalid document is not written. A stale
`expected_classification_revision` returns `classification.conflict`.
Validation runs against the model and scope at the time of the call.

## Migration

`plan_metamodel_migration` is read-only. `dry_run` is true and `writes` is
false. Moving 2.0.0 to 2.1.0 is a version-field change of `imk.json` and
`metamodel.json` together, done by a person in git. Record arrays are not
rewritten. Returning to 2.0.0 is blocked while any Foundation, Realisation,
Domain or Linkage record exists. Ordinary Requirements are not blocking
records.

New validator code is trusted code. Review it before it verifies a new model
transition. This candidate does not bump `iomr-manifest.json`, does not
rebuild `release-candidates/v0.4.0`, and does not publish a release.

## Open questions and assumptions

OQ-003, OQ-004, OQ-005 and OQ-006 are open in the canonical register
`meta/open-questions.md`. They were recorded through proposal
`proposal-556331989d4edf55c5f02df0`. The experiment decides only what a reversible
candidate needs:

- Linkage endpoints are a list of at least two domains. A relation may be
  binary (`from`/`to`) or n-ary (`participants`). One linkage per domain pair
  is not a global failure. Set `linkagePairCheck` to `candidate` in `imk.json`
  to report binary pairs that share an unordered endpoint set. OQ-003 stays open.
- A realisation may reference more than one foundation. Exactly one foundation
  is not enforced. OQ-004 stays open.
- The epistemic vocabulary above is fixed for this candidate and is not
  extensible. One object per record. OQ-005 stays open.
- Explicit empty scope matches nothing. Omitted scope is unrestricted.
  OQ-006 stays open.

## Example

`src/examples/coherent-foundations/` is a synthetic fixture: research and book
realisations, plus delivery and verification, on one foundation. It is not an
approved model. The committed tree omits `meta/open-questions.md` because the
SCL repository keeps a single register. Copy the folder out of the repository,
add a header-only `meta/open-questions.md`, and then:

```sh
./imk --root /path/to/copy api validate_model
./imk --root /path/to/copy api validate_scopes --json '{}'
./imk --root /path/to/copy api analyse_impact --json '{"record_id":"foundation-shared","change_kind":"revision"}'
./imk --root /path/to/copy api get_classification
```

MCP uses the same operation names with an `scl_` prefix.
