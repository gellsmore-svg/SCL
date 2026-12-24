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
2.0.0 projects reject Proposition, Foundation, Realisation, Domain and
Linkage, and they reject `references` and `owned_by`. Same-type names still
collide on 2.0.0.
`get_metamodel` on a 2.0.0 project has no `experimental` field.

## What 2.1.0 adds

New records sit outside the chain. They need `metadata.basis`. They do not
need evidence, and they do not trace to an Intent.

| Type | Id prefix | Role |
|---|---|---|
| Foundation | `foundation-` | Shared context other records may address |
| Realisation | `realisation-` | A purpose-specific use of that context |
| Domain | `domain-` | An organisational working context |
| Linkage | `linkage-` | An explicit surface between canonical endpoints |
| Proposition | `proposition-` | A claim that is not an Intent, Outcome, Model or Requirement |

`references` goes from Realisation to Foundation and carries `pin` with exactly
`revision` (non-empty string) and `compatibility` (`exact` or `compatible`).
`owned_by` goes from a member record to one Domain. Foundation, Realisation,
Domain and Linkage are not members. A Proposition is a member when it has an
owner. Zero `owned_by` links means the record is shared and domain-independent.

Optional `metadata.authority` has exactly `context` and `kind`. `kind` is
`foundation` or `realisation`, and `context` must be an existing record of
that type. Omitted authority is allowed.

Optional `metadata.epistemic` holds stable semantic dimensions (OQ-005
candidate): `statement_type`, `adoption` and `warrants` are required;
`applicability` (scope or qualifier), `roles` and `attribution` are optional.
No other key is accepted. It is checked only when present on a 2.1.0 project.
Requirements do not need it. A Proposition can carry an observation, a
definition or a hypothesis without being stored as a Requirement or a Decision.

- `warrants` is one uniform, non-empty collection. Each warrant has `kind`,
  `grounds` and a `rationale` of at least 20 characters, and optionally
  `applicability` and `target` (a record id, when the warrant supports another
  claim than the one holding it). Record an `unresolved` warrant with empty
  grounds when none are known; adoption is not changed by that.
- `roles` are unique `namespace:label` strings, such as `rs:working-definition`
  or `delivery:assumption`. They are meaning-bearing and so part of the
  semantic revision. A consumer's mutable labels belong in the classification
  file instead and never change a revision.
- `attribution` lists where the claim was asserted (record ids or citations),
  such as a manuscript status row. It is provenance, not grounds: a positive
  warrant citing the same location, or a wider or narrower anchor of it, is
  `epistemic.attribution`. Attribution is not an impact dependency.
- The earlier shape (`warrant`, optional `warrants`, free `role`) stays valid.
  `plan_metamodel_migration.epistemic_migration` maps it without loss: the
  warrants in order, each with a rationale saying it was migrated, and the
  role as `source:<role>`.

`description` is the one authoritative statement
of the claim; source commentary belongs in provenance, evidence or
`epistemic.role`, not in the description. `metadata.statement` is a
deprecated alias: equal to the description it is redundant, and
`plan_metamodel_migration` lists it under `alias_migration.safe` with ready
`changes` (a metadata patch value of `null` removes the key). A divergent
statement is `projection.alias` and is listed under `alias_migration.review`;
migration never chooses between the two wordings. The validator does not change
adoption, status or basis, and coherence is not treated as proof. A status
label cited as evidence is not that proof.

Statement types: premise, observation, definition, inference, hypothesis, unknown.
Adoption: adopted, provisional, undetermined, rejected.
Warrant kind: empirical, deduction, revelation, demonstration, coherence,
compatibility, unresolved, contrary.
`warrant.grounds` is a list of record ids or `alias:path#anchor` citations.
Empirical, deduction, revelation, demonstration, coherence and contrary need
at least one ground. Contrary is not positive support. Compatibility and
unresolved may be empty.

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
  A `compatible` pin with no stored contract is `unknown`. A per-foundation
  revision compares the changed record and the relationships leaving it under
  the same projection; a projection change is `unknown`. An earlier global
  snapshot or a legacy file compares only the fields it stored and is `unknown`
  with an uncertainty, never unchanged. A digest, shape, identity or symlink failure is
  `invalid`, not unaffected. When the compared view matches, the realisation
  is neither affected nor unknown. Pins are not rewritten.
- Each logical foundation's meaning has a digest (the `foundations` digest in
  a context). Commits no longer write foundation snapshots and pins are no
  longer authored (#69): history is the journal. Existing legacy archives
  in `revisions/<sha256>.json` remain readable and verified as described
  here. The id is the SHA-256 of the canonical file bytes. The envelope is
  `scl-foundation-v2`: `foundation`,
  `projection` (version and digest), that foundation's records under the
  projection, the relationships leaving them, each outside endpoint's id, type
  and retirement, and each cited source's alias, path, ref and `sha256` (bytes
  are not copied). An unrelated foundation, a consumer-local edit, a consumer
  `depends_on`, a pin or `context_selection` change, and operational metadata
  do not change a foundation's revision. Meaning, warrant, ownership, foundation
  edges, retirement of a record or an endpoint, and cited source bytes do.
  Unscoped `get_record` on a Foundation returns `foundation_revision`, its
  current digest. Nothing writes a file for it.
  `get_record` verifies the digest, the envelope, the named foundation and
  that every record and edge belongs to it before it returns a pin. A missing pin
  is `revision.unavailable`. Corrupt bytes, a bad envelope, a mismatched
  identity and a symlink path use `revision.corrupt`, `revision.shape`,
  `revision.identity` and `revision.alias`. None of those return the live
  record. An explicit revision that disagrees with the realisation pin is
  `revision.conflict`. An unscoped `get_record` stays live. An earlier
  `scl-contract-v1` snapshot stays readable through its foundation slice. A
  legacy file with no `format` key remains readable as a limited projection.

## Semantic projection

`metamodel.json` owns `semantic_projection` (versioned). It lists, for
records, metadata and relationships, the `semantic` fields that carry meaning
and the `operational` fields with the reason each is excluded; retirement is
the one status value that counts as meaning; `aliases` names deprecated
fields. Writer, reader, validation, local revision and impact all use it. A
field in neither list is `projection.unclassified` and is rejected, never
silently dropped; classify it in `metamodel.json` as a reviewed configuration
edit. A 2.1.0 project with foundation records and no projection is
`projection.missing`.
- A duplicate record id, or a record or relationship that is not an object,
  leaves `unaffected_domains` empty. The remaining domains are `unknown`.

`validate_scopes` returns every domain scope, every linkage scope, global
findings that have no record, the model scope, and `linkage_surface`.
Relationship findings are mapped through the relationship's endpoints to the
owning domain or linkage. `linkage_surface` lists each linkage's endpoints,
the domains derived from `owned_by` (a Domain endpoint contributes itself),
and the relation count.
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
combine with AND. Values inside one dimension combine with OR. A realisation
value matches that realisation's local records and the foundation records
reached by `depends_on`. `metadata.context_selection` set to `foundation` on
the Realisation includes the whole referenced foundation instead. Any other
value is `realisation.context` and matches nothing. Membership comes from
the resolved realisation view described below. With a `realisations`
dimension, type, domain ownership and membership are judged together inside
each named view, and the results are unioned; the order of named
realisations does not matter. A record held only by a pinned revision can be
assigned in a group that names that realisation. A view that is not resolved
can still accept its own local records, judged on local data, and never
certifies foundation meaning: if no resolved view matched, the result is
`classification.context`, not "outside scope". Without a `realisations`
dimension the live model decides. Labels stay independent of the semantic
revision.

## Recursive intentionality

In 2.1.0 an Intent may be refined into more specific Intents to the depth
its meaning needs (#64). `refines` runs child to parent and stays same-kind.
Intent refinement is a directed acyclic graph: several parents are allowed,
and one canonical identity is kept. Self, mutual and longer cycles are
`refines.cycle`, reported with the full path. Other record types keep the
two-level limit, and Outcome refinement still excludes vector measurement.
Validation walks no paths, so a deep multi-parent graph costs time
proportional to its records and edges. 2.0.0 is unchanged: two levels, and a
direct Outcome for every Intent.

An Intent is structurally covered by a direct Outcome, by an active Intent
that refines it (each leaf is then checked in its own right), or by a
declared gap in `metadata.gaps` (with status `partial`). That is how a
purpose still in discovery is recorded honestly. A silent gap is
`trace.coverage`. No parent needs an Outcome only because it has children.
Only local `delivers` and `refines` count; an external contribution is not
local coverage.

`get_intent_coverage` (read-only; `intent`, `as_of`, `timezone`,
`proposal_id`, paging) reports, per active Intent:
- its parents and children;
- whether it is a leaf;
- `coverage`: `direct`, `descendant`, `both` or `none`;
- its direct Outcomes, and its descendant Outcomes with the Intents they come through (a diamond is counted once);
- declared gaps, uncovered leaves, and Outcomes with no Model that a Requirement specifies;
- any refinement cycle;
- `traceable`, `blockers` and `product_ready`.

A subtree is `traceable` when every leaf has a traceable Outcome, nothing in
it declares a gap, and no cycle touches it. It is `product_ready` only when
it is traceable and nothing blocks the records in its chain (its Intents,
their Outcomes, the Models serving them and the Requirements specifying
those). `blockers` lists each one with its kind (#78):
- `open-question`: an unresolved question whose `Blocks` names that record;
- `proposed`: a record not yet integrated;
- `uncommitted`: a record that an uncommitted proposal adds or changes;
- `declared-gap`, `uncovered-leaf`, `untraced-outcome` and `cycle`.

A question counts as unresolved unless its status is `resolved` or `closed`.
Free text in `Blocks` that names no record blocks nothing. Coverage is evidence
of traceability, not proof that the parent purpose is fulfilled. The report
says so. Retired Intents are outside the active graph, and `as_of` reads the
graph recorded at that time. With `proposal_id`, the report covers an open
proposal's candidate, computed in memory and never written, so a first
proposal on an empty model can be reviewed before approval (#77). The result
adds `proposal` (id, revision, state, `candidate_valid`, finding count).
A proposal whose base is not the live model is `revision.conflict`, a
closed one is `proposal.state`, and `as_of` with `proposal_id` is
`history.scope`.

## Federated intents

Independently governed models can contribute to one another's purpose
without a shared master copy (#65). A model declares a stable `model_id` in
`imk.json`. The id is independent of where the model is stored. A record in
another model is written `model_id::record_id`, so the same local id in two
models never collides.

The consumer keeps a catalogue, `federation.json`, at its root:
`{"models": [{"model_id": "beta", "provider": {"kind": "local-folder", "path": "../beta"}}]}`.
It is location, not meaning. Moving a provider is a catalogue edit and
changes no relationship. A model that is not in the catalogue is not read.
There is no registry, network, Git or credential.

In 2.1.0 the consumer owns one relationship per contribution:
`contributes_to`, from an external Intent (`beta::intent-core`) to one of
its own Intents. Structural validation checks only what is local:
- the local target must be an Intent;
- the source must be qualified and in another model;
- `model_id` must be declared (`federation.identity`);
- duplicates are rejected (`rel.identity`).

A supplier is never written, referenced back or copied. A contribution is
not refinement, delivery, coverage or fulfilment. Local coverage still needs
local Outcomes, refinement or a declared gap.

`resolve_collective` starts at the requested Intent or the local contribution
targets. It follows active refining Intents, explicit dependencies and
consumer-owned contributions. The requesting model's catalogue authorises
every external provider, including providers reached through another model.
A return to the requesting model uses its original view. Each qualified
record appears once, with up to two representative paths. Edges identify
their type and owner. Cycle detection runs on the resulting graph.
`max_depth` (up to 64), `max_nodes` (up to 5000) and an edge limit of four
times `max_nodes` bound the traversal. The result reports truncation and
incomplete sources explicitly.

A local-folder provider checks its model files and transaction state before
and after reading. A changed provider is `unavailable` and can be retried.
The provider checks identity and path containment and uses read-only access.
With `as_of`, each model gives its own recorded transaction and cutoff.
`observed_at` identifies when the query read it. Federation provides no
global snapshot.

`proposal_id` applies the consumer's open proposal in memory, the same way
`get_intent_coverage` does, so uncommitted `contributes_to` links can be
reviewed. `supplier_proposals` maps a catalogued `model_id` to one open
proposal in that provider and applies it in memory when that provider is
read. Neither argument writes, and neither approves. The committed files
remain the default. `as_of` together with either argument is
`history.scope`, because a proposal applies to the current model. A
supplier proposal that is missing, closed, or based on a different
revision leaves that source `unavailable` and the view incomplete. A named
supplier that the traversal never opens is `federation.overlay`.
`review_contributions` still compares committed history and does not take
this overlay.

`review_contributions` compares the supplier Intent and its scoped
dependencies with the state reconstructed at the consumer's recorded link
time or the explicit `since` cutoff. `affected` includes material
relationship or dependency changes even if the Intent text stayed the
same. `unknown` identifies unavailable comparison evidence.
`retired` reports a successor when one is recorded. Review can inform a
new consumer proposal.

In 2.1.0 a retired Intent needs no coverage; it is outside the active graph.

## Recorded chronology

The candidate's temporal primitive is the recorded journey of committed
understanding (`temporal_semantics` in the schema, issue #62). The current
model stays in the canonical JSON files and stays the default read. Every
`commit_change` also appends one entry to `{model}/history/NNNNNN.jsonl`,
in the same recoverable transaction as the canonical files. Nobody creates,
names, pins or approves a baseline for that.

An entry holds the transaction sequence number, the recorded UTC commit time,
the proposal, title, origin, author and reviewer, the base and committed
revisions, the interpretation (metamodel name, version and digest), and the
digests of the semantic state before and after. For each record,
relationship, source, question or metamodel it changed, it keeps a reverse
delta to the previous state and the digest of the new one. Candidate records
keep their latest authoring event. The journal retains each transaction's
authoring events, including multiple changes to one record. The first edit
to an older record retains the previous provenance list in the reverse
delta, so existing history and receipt digests still work. Use
`get_history` with `id` for recorded events and any provenance preceding
the journal. Segments hold 256 entries and a commit rewrites only the last
one. Captured source bytes are recorded by SHA-256.

Journal files are outside the reviewed snapshot and the model revision,
because a commit time cannot be known when the payload is approved. Each
entry carries the digest of the previous entry. The independent verifier
compares the candidate with the trusted base and replays each addition
against its reviewed receipt. Evidence sources are kept outside
`history/`.

`get_record` and `find_records` take `as_of` and `timezone`. `as_of` is a
date (`YYYY-MM-DD`) or an ISO 8601 date and time. A date means the inclusive
end of that local date in `timezone` (default `UTC`): `2026-12-07` in
`Pacific/Auckland` ends at `2026-12-07T10:59:59.999999Z`. A time without an
offset is read in `timezone`; a time with an offset ignores it. The read
resolves to the last transaction recorded at or before that bound. Two
commits with the same timestamp are both included, in sequence order. If the
clock steps back, the entry keeps the last recorded time and says
`clock_held`, so order never changes. The response's `as_of` gives the
requested value, timezone, `bound`, the resolved `transaction`,
`recorded_at`, `committed_revision`, interpretation, and `stable`: false
while the bound is still in the future, because a later commit could still
fall inside it.

Recorded time is when the model knew something. A correction is recorded
when it was made and does not rewrite what an earlier date returns.
Effective time (when a claim applies) is not implemented and is not needed
unless an actual requirement emerges (#69).

A current read names the last transaction only when the live files are the
ones it committed. After an edit made outside the service, `time` has
`transaction: null`, `unrecorded_changes: true` and `last_recorded`. The
unrecorded state is never attributed to recorded history.

A read is refused with `history.unavailable`, never answered from the current
model, when the cutoff is before the first recorded transaction, when the
journal does not verify, when the current files differ from the last
recorded state (a change made outside the service), or when an unrecorded
change lies between the cutoff and now. A record that did not exist at the
cutoff is `history.absent`. `get_history` lists transactions newest first,
optionally for one id, with `verified`, `problems` and `gaps` (transactions
followed by an unrecorded change). Reads never write.

`get_record`, `find_records`, `get_trace` and `get_dependants` all take
`as_of`, scoped or not, and read one state, current or reconstructed. A
scoped read resolves the realisation from that same state: foundation
meaning is the referenced foundations' records at that time, and local
meaning is the realisation's own records at that time. They cannot come
from different times. With `closure` (the default), the context starts from
the realisation's own records and follows explicit `depends_on` edges and
the grounds and targets of each claim's warrants. A dependency the context
cannot supply is `unavailable`, and the context is incomplete. A Linkage
joins the context when all its endpoints are already in it, and it never
pulls other records in. This is relevant semantic dependency, not generic
proximity. A `references` link needs no pin. A committed
foundation change appears in every current view without editing the
reference, and a consumer that wants an earlier meaning asks for a date.
Different consumers can read at different dates. The context carries
`time` (the mode, the resolved transaction, `recorded_at` and the committed
revision), `foundations` (an internal digest of each referenced
foundation's meaning at that time), the local revision, and an `identity`
that is the resolved meaning only (realisation, selection, foundation
digests and local revision). Two times with the same meaning share it, and
a commit that changes nothing in this context leaves it unchanged. `time`
says when.

A cited source is checked against the selected time. In a current read, a
present file is `current`. In a dated read, its bytes must match the
SHA-256 the journal recorded for that transaction (written whenever a
source's digest changes), or the source's explicit git ref. Otherwise the
source is `changed`, `unavailable` or `unrecorded`, and the context is
incomplete. A realisation that still has a legacy pin keeps the earlier pin
resolver for current reads only. A dated read of it, or a realisation that
mixes pinned and ordinary references, is `history.legacy`: neither the pin
nor the current meaning is substituted. `as_of` with `revision` is
`history.scope`.

Validation, classification and impact use the same state and view.
`validate_model` takes `as_of` and `realisation`. A dated whole-model
validation checks the recorded model and lists the current files it did
not check (`not_checked`). Historical metamodel validation is not provided;
upgraded current models are validated and the limit is disclosed. Evidence
is checked against the source bytes of the selected time: the working file
when its digest is the recorded one, the bytes of an explicit git ref when
they match. Unavailable bytes appear under `not_checked_sources` with
`validation_status: partial` and `complete: false`. A realisation validation keeps findings on its records, on the relationships
inside it and model-wide findings. A realisation validation refuses an incomplete
context with `context.incomplete`, because conformance is never certified
on a partial context. `analyse_impact` takes `as_of` and `realisation`. A scoped analysis
refuses a target outside the context (`revision.context`) and reports only
domains that own records in it (`scope_domains`).
Under `revision`, a realisation with an ordinary reference is affected when
its view at that time contains the record, because it follows current
meaning. Its exposure is unknown when its context is not complete.

`put_classification` records each written document whole, with its time,
in `{model}/history/classification/`. Consumer documents are small and
written rarely. `get_classification` and `validate_classification` take
`as_of`. Each recorded write keeps the digest of the file it replaced. A
later write that finds a different file exposes an edit made outside the
service between the two, and dated reads in that interval are unavailable. A dated validation judges the classification recorded at that time
against the model at that time (`time` and `classification_as_of` in the
result). Before the first recorded write, or after an edit made outside the
service (which has no known time), the classification is
`history.unavailable`. A realisation view that is unresolved or incomplete
certifies only the realisation's own records; anything else is
`classification.context`.

`diff_history` compares two times (`from_as_of`, and `to_as_of` or
current), for the whole model or within one realisation's context, and
lists added, removed and changed records, relationships, sources and
questions, with both bodies. `id` narrows it to one identity. Projects that existed before the journal have no recorded
chronology for their earlier commits. Receipts carry no time, so none is
invented, and those dates read as unavailable. The journal is written for
every project, because it is storage, not part of the 2.0.0 or 2.1.0
record contract.

## Optional validated export

`export_model` (read-only; `as_of`, `timezone`, `realisation`,
`include_sources`) returns a portable JSON baseline for a product consumer
that asks for one. Ordinary reads never create one. It holds the records
and relationships of the whole model or of one realisation's context, the
full metamodel as `interpretation`, the resolved `time` (and `context` for a
realisation), each source's alias, path, ref, status and the SHA-256 of the
bytes selected at that time (with the bytes on request, when they verify),
a validation result and a `digest` over everything else. It has no creation
time, so the same request on the same history gives the same bytes. An
invalid model is `export.invalid`. An incomplete context, including a cited
source whose bytes do not match, is `export.incomplete`. Neither is
exported as a baseline.

`scl.baseline.verify_export` and `ExportedModel` check portable JSON as
bounded data. They verify record and relationship shape, selected edge
endpoints, the metamodel identity and digest, and each included UTF-8 source
against its declared SHA-256. Embedded content stays in memory. Exports
identify local scope and list any qualified external references explicitly.
`not_checked` lists omitted source bytes, external content and
whole-model checks outside a realisation export. Export digests provide
integrity checks. Authentication requires separate trust.

An export is untrusted, inert data: nothing in it is evaluated, imported,
installed, dispatched or fetched, and text that describes code stays text.
Unknown fields, including execution or package directives, are refused even
when the digest is recomputed. A verified result reports `meaning`:
structural and content integrity only, not authenticity, trust or
authorship (#70).

## Resolved realisation view

Current and dated operations use the same selected record graph. The
`closure` selection starts with the realisation's own records and follows
explicit dependencies, warrant references and ownership. Linkages join
when their endpoints are selected, and their own dependencies are resolved
as well. The `foundation` selection includes all records in the referenced
foundations. Context identity covers the selected records and edges,
interpretation and cited source digests. A change to unrelated content
in a selected foundation leaves the identity unchanged. Missing required
records or source bytes leave an explicitly incomplete view. See
[Legacy pins](#legacy-pins) for compatibility reads.

`min` and `max` are integers, `0 <= min <= max <= 32`. Cardinality 0 is
`min` 0, `max` 0 and an empty label list. `min` cannot exceed the number of
distinct labels. A group with `min` greater than 0 must assign that many
labels on every record in scope, including a record with no assignment.
`min` 0 permits omission. An invalid document is not written. A stale
`expected_classification_revision` returns `classification.conflict`.
Validation runs against the model and scope at the time of the call.

## Migration

### Legacy pins

A pin named a content-addressed foundation revision and carried no time.
Moving a pinned consumer to chronology is a decision, so nothing converts
pins automatically. `plan_pin_migration` (read-only, optional
`realisation`) reports, for each pinned `references` link:

- `archive`: whether `revisions/<sha>.json` verifies (`resolved`,
  `partial` for a legacy envelope, `unavailable` or `invalid`);
- `meaning`: `unchanged` when the pinned meaning equals the current
  foundation, `diverged` (with `differing_records`) when it does not, and
  `unknown` when the archive cannot show it (an earlier envelope stored
  another projection, or there is no archive);
- `recorded`: the recorded transactions in which the foundation had exactly
  that meaning (`from`, `until`, `still_current`), found by walking the
  verified journal back from now. Otherwise `null`, with `undated_reason`.
  No date is invented;
- `changes`: the proposal changes that replace the pinned link with an
  ordinary one. The new link's rationale states the pin, whether meaning
  diverged, and the recorded date if any.

Applying `changes` is an ordinary proposal with ordinary review. The removed
pinned link stays in the journal, and `revisions/` is never changed. A
new pin cannot be authored: `add_relationship` with `pin` is
`realisation.pin`.
`get_record` with `revision` still reads an archived snapshot, labelled
`archive.dated: false`. A dated scoped read of a realisation that still has
a pin resolves only where each pin equals the foundation meaning recorded at
that cutoff, because the view is then exactly what the pin meant.
Elsewhere it is `history.legacy`. A project with no journal is
`unrecorded`: its pins are undated, and dated reads are unavailable until
recorded history begins with its next commit.

### Metamodel version

`plan_metamodel_migration` is read-only. `dry_run` is true and `writes` is
false. It returns `migration_change`, a `migrate_metamodel` change to propose
on its own. That proposal is reviewed, approved and committed like any other:
it installs the shipped metamodel byte for byte and sets `metamodelVersion`
(and `model_id`) in `imk.json` together, with a receipt and a journal entry
that trusted replay reproduces with trusted code. Record arrays are not
rewritten. Editing the two files by hand is an unreviewed transition and the
trusted boundary rejects it.

Moving to 2.1.0 requires a `model_id`. Once set it is a stable identity and a
migration cannot change it. A `metamodel.json` that differs from the shipped
file for its version is customised and is not replaced; it needs a designed
migration. A migration changes the model revision, so open proposals must be
rebased with `update_proposal` and reviewed again.

Returning to 2.0.0 is the same operation and is refused while any
Proposition, Foundation, Realisation, Domain or Linkage record exists.
Ordinary Requirements are not blocking records. A 2.1.0-only relationship does
not become valid by changing the version back to 2.0.0. After 2.1.0 writes, a
record's current provenance keeps only its latest event and earlier events live
in the chronology journal; `get_history` still returns them at 2.0.0, but
tooling that reads only inline provenance will not.

New validator code is trusted code. Review it before it verifies a new model
transition. This candidate does not bump `iomr-manifest.json`, does not
rebuild `release-candidates/v0.4.0`, and does not publish a release.

## Open questions and assumptions

OQ-003, OQ-004, OQ-005, OQ-006 and OQ-007 are open in the canonical register
`meta/open-questions.md`. OQ-003 through OQ-006 were recorded through proposal
`proposal-556331989d4edf55c5f02df0`. OQ-007 records the consumer-label gap from
the Relational Substrate proving ground. The experiment decides only what a reversible
candidate needs:

- Linkage identity (OQ-003 candidate, now the default): one linkage per
  unordered endpoint set within one governing context (`metadata.authority`),
  with its directed meanings inside it; a second one is `linkage.pair` for
  both. Distinct entity pairs in the same domains coexist, and so does the same
  pair in another context. An exception sets `distinct_meaning` with a
  `distinct_reason`. A relation is a directed pair (`from`/`to`, two different
  endpoints) or irreducible n-ary (`participants`, three or more endpoints); the
  same meaning twice is `linkage.relation`. A linkage of three or more endpoints
  whose relations are all pairwise is `linkage.reducible`. A Domain endpoint is
  a legacy shortcut (`linkage.domain-endpoint`) unless `domain_subject_reason`
  says the domain itself is the subject. An endpoint with no owning domain is
  shared meaning: it is allowed and listed under `unowned` in
  `linkage_surface`, never given an owner. A retired endpoint is reported.
  `plan_metamodel_migration.linkage_migration` merges duplicates (relations
  into the first by id, the others retired with it as successor) and lists
  domain shortcuts and reducible linkages for review. `linkagePairCheck` in
  `imk.json` no longer has any effect. Impact follows linkage endpoints and
  warrant grounds and targets, as well as `depends_on`; foundation revisions
  record their identities. OQ-003 stays open.
- A realisation may reference more than one foundation. Exactly one foundation
  is not enforced. A pin names a stored contract when that revision file
  exists. OQ-004 stays open.
- Epistemic dimensions and the uniform warrant collection are described
  above. Consumer vocabulary maps into namespaced roles or classification
  labels, not new universal values. `contrary` requires grounds and is not
  positive support. A Proposition is available for claims that are not
  requirements. OQ-005 and OQ-007 stay open.
- Explicit empty scope matches nothing. Omitted scope is unrestricted.
  Realisation scope follows `depends_on` unless `context_selection` is
  `foundation`. OQ-006 stays open as a proposal.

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
