# Consumer proving on SCL main 89a44c2 (#89 C, first slice)

Read-only. Each candidate is a `git archive` of its PR's remote head in a
scratch directory; no product checkout, branch or remote was written.
Run: `python -I prove_consumers.py <scl-root> <scratch-dir>` (raw: `report.json`).

| Consumer (PR, head) | Proposal | Changes | Valid | Intents traceable | product_ready | Blockers |
|---|---|---|---|---|---|---|
| Abigail #1 `c54fd06` | `proposal-028ef4af…` | 125 | yes, 0 findings | 9/9 | 0 | 126 uncommitted |
| Tirzah #88 `fbe6256` | `proposal-7eca459b…` | 159 | yes, 0 findings | 6/6 | 0 | 110 uncommitted |
| Ellensúly #9 `7f9beef` | `proposal-6373a46a…` | 118 | yes, 0 findings | 6/6 | 0 | 87 uncommitted |
| Mahalath #29 `53b75a0` | `proposal-e3d250eb…` | 72 | yes, 0 findings | 4/4 | 0 | 45 uncommitted, 12 open-question |
| Deborah #23 `7ef9cf9` | `proposal-08a5bd5d…` | 69 | yes, 0 findings | 4/4 | 0 | 44 uncommitted, 11 open-question |

All five are 2.1.0 projects with unique `model_id`s, valid current models
(empty until approval), and an open proposal whose base is still the live
revision. Coverage with `proposal_id` computes each candidate in memory: every
intent chain traces, and none is reported product-ready, because its records
are uncommitted (and, for Mahalath and Deborah, its own questions are open).
No consumer needs to re-propose to use SCL main.

## Finding: model revision depends on line endings
The first run reported Deborah's proposal as `revision.conflict`. The cause
was the export, not Deborah or SCL: that clone has `core.autocrlf=true`, so
`git archive` wrote CRLF files. A fresh `bootstrap_project` with SCL 43c0ba1
reproduces Deborah's recorded base `b397f135…` exactly, and the CRLF copy
hashes to `eef85654…`.

The model revision hashes raw bytes. So a checkout that converts line endings
(Windows `autocrlf=true`, some archive or CI tooling) sees every open
proposal as stale, and trusted replay would compare different bytes.
Normalising inside the hash would change every existing revision, receipt and
proposal base. The non-breaking option is for `bootstrap_project` (and the
docs, for existing projects) to add a `.gitattributes` that pins SCL-managed
files to LF. Owner decision; not built.
