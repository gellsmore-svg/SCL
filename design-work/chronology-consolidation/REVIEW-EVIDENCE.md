# Chronology consolidation review evidence

The candidate starts at PR #74 (`d37be8c`) and includes the merged #72 handoff
(`9ef2879` on `main`). The service updated
`proposal-5dbad8f809ee533e576b07d8` from 69 to 70 changes by extending the four
existing requirements and declaring their shared source. Candidate validation
returned zero findings. The proposal is open for human model review.

- #64 and #65 cover active recursive Intent scope, supplier dependency review,
  scoped catalogue authority, bounded paths, cycles and provider changes during
  reads. Contribution edges remain consumer owned.
- #69 covers context identity for selected meaning and source bytes, Linkage
  dependency closure, dated source validation and partial conformance when
  evidence is unavailable.
- #67 preserves legacy reverse deltas and receipts when an edit compacts the
  current record. The per-record history query exposes the archived authoring
  events. The migration test reads the same dated record before and after
  compaction and restart.
- #68 local trusted replay accepts reviewed transitions and recorded
  classification writes. Tests reject direct canonical changes, history
  truncation, rewritten authoring metadata and inconsistent classification.
- #70 checks malformed paths, encoding, embedded source and metamodel digests,
  missing endpoints and incomplete scoped graphs. The dated product fixture
  runs with a portable export outside its original checkout. Local exports
  preserve qualified external references and disclose their scope.

## Local verification

Python 3.12.3 passed all 243 tests with the MCP and PQ extras, including
the stdio and optional signature cases. Framework validation and
`./imk validate --strict` passed. The regenerated traceability matched
the tracked file, all six agent workflow scenarios passed, and
the amended proposal preview reported `proposed` and `valid`.

## Measurements

Each row represents 2,000 service writes without Git, using Python 3.12.3 on
the coherent example. The model and classification benchmark processes ran
concurrently for part of the measurement.

| Workload | Current file at start → finish | Journal bytes per write | Mean write time, first → last tenth |
| --- | ---: | ---: | ---: |
| Foundation record | 15,018 → 15,560 bytes | 1,835 | 133.3 → 135.1 ms |
| Local records | 15,018 → 17,739 bytes | 1,838 | 133.7 → 135.9 ms |
| Classification | 1,092 → 1,121 bytes | 1,053 | 25.0 → 24.5 ms |

Both model runs generated zero foundation snapshots, verified all 2,000
journal entries and resolved sampled dated records after restart. The current
read took 4.4–4.5 ms. The classification run recovered its first recorded
document after restart.

## Hosted release gate

The GitHub API returned `startup_failure` and zero jobs for runs
`47797584536` and `47806172611`. SCL is public, has no applicable custom
Actions event policy, and `main` currently has no required branch rule.
GitHub's default public-repository policy began blocking
`pull_request_target` on 2 December 2026. The repository administrator
needs an active event policy scoped to `.github/workflows/iomr-governance.yml`
that permits `pull_request_target`. A new hosted run must demonstrate the
trusted job on a protected base. See [hosting setup](../../docs/api-modelling.md#authoritative-boundary-and-hosting-setup)
and [GitHub Actions policies](https://docs.github.com/en/actions/how-tos/administer/control-workflow-execution).

The GitHub policy and branch rules still require owner action. Model approval
and release approval remain separate.
