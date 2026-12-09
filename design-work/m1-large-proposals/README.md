# Large proposals end to end, consumer refresh and federation blockers (M1)

9 December 2026. SCL's slice of collective milestone M1, from the first
CURRENT NEXT TRANCHE in [BUILD-NEXT.md](../../BUILD-NEXT.md). No canonical
model was written, nothing was published, and nothing was approved on the
owner's behalf.

## (1) Large proposals through the real service

`tests/large_proposal_benchmark.py` drives the actual `ModelService` on a
disposable scratch model. Each operation size runs in a fresh process.

- **Phases:** `propose_change`, `validate_proposal`, `update_proposal` (full
  replacement), `preview_change`, `approve_change`, `commit_change`, then a
  fresh reload and `validate_model`.
- **Workload:** coherent requirement records with their `specifies` links,
  plus one or two questions.
- **Approval:** the scratch reviewer identity `scratch-benchmark`, on
  temporary models only.
- **Controls:** a stale expected revision, one invalid operation in a full
  batch, and an injected disk failure on the fourth file replacement of a
  full-size commit.

```sh
python tests/large_proposal_benchmark.py 225 1000 5000 10000
python tests/large_proposal_benchmark.py --profile 1000
python -m unittest tests/test_large_proposal_end_to_end.py
```

### Profile and fixes

On `main` (`a84347d`), every phase grew roughly quadratically. cProfile at
1,000 operations attributed about 65% of the time to `digest`/`canonical`,
with 3,026 calls. The cause was `domain._provenance` rehashing the whole
change list once per record. The next largest term was `dependants`, which
rescanned every relationship and node for each visited record.

- **Change-list digest.** `apply_changes` now hashes the change list once per
  call and `_provenance` reuses that value. The value is the same, and the
  signature of `_provenance` is unchanged. At 1,000 operations this took
  digest calls from 3,026 to 38.
- **`dependants`.** It now builds the reverse adjacency once per call. The
  result was checked against the original algorithm from every record of
  SCL's own model, which includes interaction steps.

Results are identical, apart from the speed:

- `validate-framework.py` and `imk validate --strict` report 0 errors.
- `TRACEABILITY.md` regenerates byte-identical.
- The suite has 3 new tests. The only failures are 2 ML-DSA signature
  tests that also fail on `main` in this environment, because the
  `cryptography` package (from the `pq` extra) is missing here.

### Measurements

Median times in milliseconds from one run per size on one machine.
Raw output: [fixed](fixed-2026-12-09.jsonl) and
[main a84347d](main-a84347d-2026-12-09.jsonl).

| Ops | Request bytes | Code | propose | validate | update | preview | approve | commit | reload+validate | Peak RSS |
| ---: | ---: | --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| 225 | 72,941 | main | 101 | 89 | 102 | 86 | 100 | 152 | 7 | 32 MiB |
| 225 | 72,941 | fixed | 40 | 24 | 38 | 24 | 43 | 88 | 8 | 31 MiB |
| 1,000 | 325,224 | main | 1,399 | 1,279 | 1,298 | 1,284 | 1,297 | 1,445 | 12 | 48 MiB |
| 1,000 | 325,224 | fixed | 121 | 104 | 125 | 104 | 125 | 188 | 11 | 47 MiB |
| 5,000 | 1,631,721 | main | 31,558 | 33,859 | 32,157 | 37,905 | 33,233 | 33,819 | 41 | 129 MiB |
| 5,000 | 1,631,721 | fixed | 1,453 | 1,636 | 1,587 | 1,634 | 1,770 | 1,877 | 36 | 126 MiB |
| 10,000 | 3,266,721 | fixed | 5,374 | 6,592 | 5,756 | 7,047 | 7,183 | 7,204 | 77 | 233 MiB |

10,000 operations on `main` was not run. At its quadratic rate each phase
would take about two minutes.

**The controls passed at every size, on both code versions:**

- A stale revision gives `revision.conflict`.
- One invalid operation rejects the whole request with `change.operation`.
- The injected failure part-way through a commit returns an error. The
  canonical snapshot and model revision are unchanged, and the
  transaction journal is cleared.

**Larger proposals still cost more than proportionally.** From 5,000 to
10,000 operations each phase took about four times as long. The profile's
remaining per-change term is `foundations.names_conflict`, which scans
every node for each added record. Indexing it safely means maintaining the
index across renames within a batch, so it was left for a reviewed change.
Every phase also re-evaluates the whole candidate, which makes a full cycle
at 10,000 operations about 40 seconds. Request bytes stay well under the
40 MB guard.

## (2) Consumer models and Abigail's 225-operation amendment

`design-work/consumer-proving-89/prove_consumers.py` was rerun unchanged
against SCL `a84347d`. It used fresh clones of each consumer's active
branch (the local Abigail and Milcah checkouts cannot fetch, because some
`.git/objects` directories are owned by root). Raw output:
[report-2026-12-09.json](../consumer-proving-89/report-2026-12-09.json).

| Consumer | Head | Proposal | Changes | Valid | Base live | Intents traceable | Blockers |
| --- | --- | --- | ---: | --- | --- | --- | --- |
| Abigail | `533743b` | `028ef4af…` @ `56b7ca8d` | 183 | yes, 0 findings | yes | 9/9 | 38 open-question (local), uncommitted |
| Tirzah | `0dddf75` | `7eca459b…` @ `d1d2da7b` | 177 | yes, 0 | yes | 6/6 | uncommitted |
| Ellensúly | `2d96dbb` | `6373a46a…` @ `7e816b07` | 118 | yes, 0 | yes | 6/6 | uncommitted |
| Mahalath | `95e37b9` | `e3d250eb…` @ `88256910` | 83 | yes, 0 | yes | 4/4 | uncommitted |
| Deborah | `c0a75e8` | `08a5bd5d…` @ `46556929` | 70 | yes, 0 | yes | 4/4 | 2 open-question (local), uncommitted |
| Keturah | `04aa2fa` | `674a9978…` @ `01249316` | 75 | yes, 0 | yes | 4/4 | uncommitted |
| Milcah | `2ebb410` | `2fcadc68…` @ `bb70b6c7` | 73 | yes, 0 | yes | 4/4 | uncommitted |

Mahalath has since amended its proposal to `361992ee` (see the Mahalath
repository).

**Abigail's amendment applies on the merged service.**
`HARNESS-AMENDMENT-REQUEST.json` at Abigail `533743b` was applied with the
real `update_proposal` to an exact archive copy of that head:

- The base `368fe1d4…` and proposal revision `56b7ca8d…` matched.
- All 225 operations were accepted in 172 ms, giving proposal revision
  `055fc2caef253a473eb33efa1b9e16b8bfe502964b5a7311a78fe308429b2539`. This
  is exactly the isolated revision Abigail recorded, so the application is
  reproducible.
- The proposal validated with 0 findings, and the preview showed 0
  findings and nothing destructive, with candidate
  `cf5125b568e397bc823583653511963687260468e58ebdc2d82eb58c27693365`.
- 9 of 9 intents were traceable, with 0 cycles.

Nothing was written to Abigail. Abigail applies the amendment to its real
proposal itself, and SCL is no longer a blocker for that.

**Local and collective blockers.**

- **Local:** open questions in Abigail (38) and Deborah (2), and every
  consumer's records being uncommitted. Uncommitted records clear when
  that consumer's own owner approves.
- **Collective:** listed in (3).

## (3) Federation blockers

No consumer has any canonical intents yet: all seven current models have 0,
because every model is still a pending proposal. No proposal declares a
`contributes_to` link.

A federated contribution is owned by the consumer and must name a reviewed
canonical supplier intent identity. Today there is no such identity to
name, and the local target intent of each consumer is uncommitted as well.
The order is therefore:

1. A supplier's owner approves and commits its proposal.
2. The consumer adds `contributes_to` links that state what each supplier
   intent contributes.
3. Those links are reviewed in the consumer's own proposal.

The earlier [federation rehearsal](../federation-rehearsal-89/README.md)
shows that the machinery behaves correctly once that order is followed.
Its links were mechanical fixtures, not contribution claims.

Whether SCL should require each `contributes_to` to state its contribution
in a structured field, rather than in its rationale alone, would change the
2.1.0 contract. That is an owner decision, so it was not built.

## PR #91 (increment A) and the 2.1.0 self-migration

PR #91 was merged onto `main` `a84347d` in a scratch worktree, with no
conflicts. The trusted governance transition passed with 0 findings, strict
validation was valid, and the base `ea35d408…` is unchanged. The proposal is
at `13352b69…`: valid, 0 findings, 80 changes, `proposed`, not approved.

The current service produces candidate `379429ff…` rather than the
`f1621a5a…` recorded in the PR's approval document. The PR branch now
carries a dated reverification section (commit `32cfec8`). The approval
commands are unchanged.

The 2.1.0 self-migration stays a separate `migrate_metamodel` proposal,
applied after #91 is committed, as rehearsed in
[self-migration-89](../self-migration-89/REHEARSAL.md). Nothing was merged
or approved.

Questions #92, #90, #68 and #40 remain open.
