# M2 SCL governance evidence

The tested main commit was `596e51fce87e6326f17c8e33e3dc2a5fa569e08c`.
It includes the merged 2.1.0 migration and large-proposal work from #91 and
#99. Current protected model revision is
`ea35d4086e97303e862e32cfa5b1794f2d4f06d00a397bfaa10bf7828de2449c`.

## Pending owner review

The actual SCL service previewed `proposal-5dbad8f809ee533e576b07d8` with
80 operations and zero findings. Its proposal revision is
`13352b691d773968beedc1d3e047c097432f98a0028b0b949547ed534df94e68`.
The preview candidate revision is
`379429ff5cdee17128602ca85823fe7d3f244912d49a5ceebeb9b99884cc33b2`.
The proposal is pending formal review. Run these commands in the SCL
checkout only when the appointed reviewer is ready. The caller supplies
the authorised reviewer identity in `SCL_REVIEWER`. Inspect the current
proposal and approval payload before executing the last two commands.

```bash
set -e
scl_proposal=proposal-5dbad8f809ee533e576b07d8
scl_base=ea35d4086e97303e862e32cfa5b1794f2d4f06d00a397bfaa10bf7828de2449c
./imk api get_context
./imk api get_proposal --json "$(jq -nc --arg id "$scl_proposal" '{proposal_id:$id}')"
./imk api preview_change --json "$(jq -nc --arg id "$scl_proposal" --arg reviewer "${SCL_REVIEWER:?Set the authorised reviewer identity}" '{proposal_id:$id,reviewer:$reviewer}')"

./imk api approve_change --json "$(jq -nc --arg id "$scl_proposal" --arg identity "$SCL_REVIEWER" --arg base "$scl_base" '{proposal_id:$id,identity:$identity,expected_revision:$base}')"
./imk api commit_change --json "$(jq -nc --arg id "$scl_proposal" --arg base "$scl_base" '{proposal_id:$id,expected_revision:$base}')"
```

The local preview reported `signature_required=false`. If the review
host configures allowed signers, supply `signature` with the exact preview
payload signed by that reviewer, following the [API approval contract](../../docs/api-modelling.md#approval).

The SCL self-model remains on 2.0.0. A separate single-operation
`migrate_metamodel` proposal to 2.1.0, with `scl` as the candidate stable
model identity, passed in a disposable exact-main checkout with zero
findings. Its scratch proposal was `proposal-36e4d63e23ed32499f3f6921`,
proposal revision
`640e21213b08bc9b1db75acb860b108033f912882c46ea2e5f5a99ddf49f0d21` and
candidate revision
`fdd46fbdfb65632884df825e4a33fe72575257e3e8a6fcbf639e7172eed89831`.
The owner must choose the stable identity and review the separate transition
against the actual current base. After either proposal commits, refresh and
rebase any remaining draft before seeking approval.

## Behavioural evidence

The baseline suite passed 301 tests with `.[mcp,pq]`. The candidate suite
passed 310. Framework checks and strict model validation passed, generated
traceability matched byte for byte, and all six service workflow evaluations
passed. The trusted-main verifier accepted the code-only transition.
The read-only context adapter returned two granted records and one separately
granted question at the exact SCL model revision above.

Seven projection-patch cases exercise actual SCL service preview, approval,
persistence and trusted replay. A disposable ML-DSA-65 signer approved
the exact old and new hashes. The cases cover unapproved and forged
transitions, stale file bytes after rebase, an explicit foundation scope,
unclassified data and mixed legacy warrant/attribution, stable exact pins,
changed or compatible pin semantics, and interrupted-write recovery.
The synthetic legacy singular warrant and a separate attributed unresolved
claim survived unchanged in the signed case. The amendment follows the
governed transition and optional authenticated approval requirements
already represented in the SCL model.

The synthetic inquiry fixture used two existing Intent chains to express
different commitments for research and publication. It preserved a null
result alongside an unresolved hypothesis, a scoped decision to defer,
and a dependency on a discriminating method. The real service retrieved
the dependency and reported the decision as affected by a change in that
method. Re-reading left the committed revision unchanged. Current IOMR
can express this formal scope and trace. Machine interpretation of natural
language conditions, epistemic warrant evaluation, and scheduling are
outside the demonstrated behaviour.

## Reopening conditions

The projection patch is available for review as code. A consumer transition
requires that code in its trusted base and separately authorised review of
the exact model hashes and foundation scope. A compatible legacy pin or a
changed exact context needs specific preservation evidence before reopening
the migration for that model. A singular warrant containing attribution
requires a separately grounded epistemic amendment if its shape is invalid.
Neither the 436-operation RS rehearsal nor the scratch self-model migration
was integrated. A future federation proposal needs canonical identities
and actual supplier revisions.
