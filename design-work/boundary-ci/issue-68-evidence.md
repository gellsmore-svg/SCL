# #68 evidence: the authoritative boundary

## Hosted workflow: why it never starts

Read-only investigation; no setting was changed.

- **Every run since 6 December fails at startup.** `IOMR authoritative boundary`
  (`.github/workflows/iomr-governance.yml`, event `pull_request_target`) has
  49 runs from 2026-12-06 to 2026-12-07, all `startup_failure`. The latest,
  47861816740 on PR #85, has 0 jobs and a check suite with 0 check runs.
  No workflow code ran.
- **Every earlier run succeeded.** All 4 successes were on 2026-11-15, and
  there were no runs between 15 November and 6 December.
- **The other workflow is unaffected.** The `scl` workflow (`push` and
  `pull_request`) succeeds on the same commits.
- **Repository settings are not the cause.** Actions is enabled, all
  actions are allowed, and default workflow permissions are `read`.

This is consistent only with GitHub's default event policy for public
repositories, which blocks `pull_request_target` from 2 December 2026 (see
https://docs.github.com/en/actions/reference/security/securely-using-pull_request_target).
The policy cannot be read through the API used here, so the final
confirmation is the policy insights page in the repository settings.

### Owner action (exact)

1. **Settings → Actions → Policies**: create an active event policy that
   allows `pull_request_target` for `.github/workflows/iomr-governance.yml`
   only. Check the policy insights page to confirm it was the blocking rule.
2. Re-run the workflow on an open PR, or push to one, and confirm the job
   `signed-model-transition` starts and passes for a reviewed transition.
3. Keep workflow permissions read-only. Do not broaden `pull_request_target`
   to other workflows.

### Scope of trust

`pull_request_target` runs the workflow from the PR's base branch. For a
stacked PR the base is a feature branch, not the protected `main`, so
those runs are not an independent protected authority. Only runs against
`main` check candidates with protected trusted code. No signature is
required by default; ML-DSA stays optional.

## Local trusted replay: history integrity

The replay in `scl/governance.py` (strengthened in 874fbca) requires each
reviewed model transition to add exactly one journal entry that the trusted
code rebuilds and matches. It refuses history added without a transition,
and history that is rewritten or truncated. It checks classification
history the same way.

| Case | Test |
|---|---|
| Legitimate chronology extension passes | `test_compaction_preserves_legacy_reverse_deltas_and_receipts`, `test_trusted_boundary_refuses_history_added_without_its_reviewed_transition` |
| History-only addition: a well-chained entry with no model change (new in this PR) | `test_trusted_boundary_refuses_history_added_without_its_reviewed_transition` |
| An extra fabricated entry riding on a real reviewed transition (new in this PR) | same |
| Tail deletion (truncation) | `test_compaction_preserves_legacy_reverse_deltas_and_receipts` |
| Forged entry metadata (reviewer) | same |
| Forged classification entry; unrecorded classification file edit | `test_trusted_boundary_checks_classification_history_and_file` |

The two new cases pass on the code before this PR: they make the
existing refusals explicit. A digest chain is integrity, not
authentication; the trusted anchor is the protected base branch's code
replaying reviewed proposals and receipts.

## SCL model

The acceptance of `requirement-recoverable-semantic-chronology` in the open
proposal now states the boundary's history rule, amended through the service.
