# API-driven IOMR implementation report

Baseline: main commit `9a15bf0d214482931f66c880384ee2d5f222f7d3` (SCL 0.3.0).
Candidate: 0.4.0-rc.1 / Python package 0.4.0rc1. Metamodel: unchanged at iomr-evolved 2.0.0.

## Implemented architecture

`ModelService.execute` is the reusable JSON application contract. The CLI `api`
commands and 23 named stdio MCP tools call it. Domain candidate application and
validation live in `domain.py`; the existing structural validator remains central.
`Storage` abstracts persistence and `JsonStorage` supports legacy/custom directories,
split files, deterministic serialization, ownership preservation and path containment.
No database or HTTP server was introduced.

Discovery includes focused context, metamodel and exact API schemas, record search,
record lookup, traces, dependants and revisions. Coherent changes support additions,
updates, relationship additions/removals, retirement/supersession and source declarations.
Semantic helpers create identities and parent links automatically. Complete transactions
may contain new models, new participants, constraints and links without intermediate validity.

## Approval, integrity and publication

Proposals remain separate from canonical arrays. Candidate validation checks the whole
graph plus the existing framework/behaviour gates for framework checkouts. Skill discovery
still gates significant operations. Validation never grants approval.

The receipt binds the reviewer identity, proposal content, prior revision and resulting
file hashes, including evidence and generated documents. `approve_change` records that
identity. A detached ML-DSA signature is optional, through `SCL_ALLOWED_SIGNERS` outside
the checkout, and is not required for ordinary review. Commit still requires that
approval, the current revision, and a valid candidate. Original inference, basis, status, evidence, author
claim, prior record digest and reviewer remain in provenance; approved inferred records
project to derived basis. Each entry also keeps the record's `claimed_basis` as
submitted (#90), so an owner-stated record carried in an `ai-inferred` proposal is
distinguishable from an inference after commit without being promoted. The unsafe legacy `integrate_slice` writer now fails closed.

Optimistic revisions and OS locks prevent cooperative lost updates. Prepared JSON and
documents use an undo journal, per-file replacement and recovery. Rollback includes the
proposal and receipt. POSIX readers share a lock. This is recoverable multi-file writing,
not filesystem-wide atomicity; external readers/writers that ignore the lock remain a
limitation. Complete changes should be published in one guarded Git commit/ref update.

The trusted verifier checks reviewed transition continuity, verifies proposal digests,
replays reviewed operations in a fresh data-only workspace using trusted code, then
validates the final graph and generated documents. It rejects direct canonical edits,
forged receipts and file maps inconsistent with the reviewed operations. Candidate
code is never imported. Evidence cannot alias mutable outputs or service state.

## Compatibility and intentional changes

Existing `imk`/`scl`, framework/strict validation, release validation, consumer manifests,
Cairn export/check/proposal, role narratives, Mermaid exports and independent read-only
exports remain. Model-location discovery and generated source labels now respect consumer
configuration. Historical v0.1.0–v0.3.0 release snapshots are unchanged. An experimental
`iomr-evolved` 2.1.0 candidate is opt-in per project. The framework self-model stays
2.0.0. Read `docs/metamodel-2.1.0.md`.

Intentional changes: `integrate_slice` raises `approval.required`; use `import_slice`,
complete the proposal and obtain verified review. Relationship ids now must be present
and unique. Retired records cannot be modified through the service. Source evidence
cannot point at mutable canonical outputs or internal service state. A new source can be
declared without hand-editing configuration, but changing an existing source or arbitrary
storage migration requires a new source version or explicit administrator baseline migration.

## Verification

- **83 tests passed**, including the original 34 tests, real MCP in-process and stdio
  clients, CLI/service equivalence, semantic candidates, evidence/participants/steps,
  approval/provenance, reviewed replay rejection, concurrent subprocess writers,
  revision conflicts, injected write failure and journal recovery.
- `python3 validate-framework.py`: VALID, zero errors.
- `./imk validate --strict`: VALID, zero errors.
- Traceability export byte comparison: passed. Role-document consistency is included
  in strict validation and successful mutation tests.
- Copied candidate kit: source snapshot and aggregate digest match; standalone consumer
  manifest/model validation and API context discovery pass outside the checkout.
- Clean optional-MCP installation verified with the official MCP SDK 2.3.x.
- Six repeatable agent scenarios A–F passed. See `agent-evaluation.md` and its JSON data.
  A known-parent Requirement requires one authoring call after revision discovery;
  preview, reviewer identity, and commit remain separate review steps. A detached
  ML-DSA signature is optional.
- Independent instruction trial reached a valid pending proposal with no direct file
  edits. Its schema-discovery/read-lock findings were fixed; a follow-up verified the
  exact schema operation and concurrent reads successfully.

GitHub regression CI now covers Python 3.11, 3.12 and 3.13 with the MCP extra and the
ML-DSA test signer. GitLab runs the same checks. Remote CI
results are separate from these local results and must be inspected on the pull request.

## Prepared but not authorised or activated

1. **Self-model integration:** proposal `proposal-c62f6d6c2c6a837f93e3d620` is valid and
   has no reviewer approval. It reuses existing Intents, Outcomes and participants, adds two interaction
   Models, ten requested Requirements and one explicitly inferred Decision about detached SSH review.
   Views in `internal/api-model-preview` are labelled pending. The canonical model is
   valid and unchanged; no human model approval has been invented. The living service records
   a reviewer identity. When a host requires a signature, that signature is ML-DSA.
2. **Hosting enforcement:** the GitHub trusted-base workflow and GitLab policy template
   are implemented. Ordinary review needs no key. An administrator may set an ML-DSA
   allowed-signers file outside the checkout, then activate required
   checks and protect the branch and trusted code. The first PR is a reviewed trust bootstrap;
   its base does not yet contain this checker. GitLab needs a separately protected policy
   job or external required check. Local filesystem writes are not technically prevented.
3. **Release:** a reproducible 0.4.0 candidate, change notes, upgrade guide and validation
   checklist are prepared under `release-candidates/v0.4.0`. No final release, tag or
   package is published. Human release approval is still required after reviewing the
   final model and candidate bytes.
4. **Deferred scope:** HTTP hosting, remote identity providers, databases, arbitrary
   metamodel execution and a fully atomic Git-backed publication adapter. The current
   service exposes extension boundaries without claiming these are implemented.

## Main review entry points

- `src/tooling/scl/service.py`, `domain.py`, `storage.py`, `approval.py`, `governance.py`.
- `src/tooling/scl/contracts.py`, `mcp_server.py` and the `cli.py` API adapter.
- `tests/test_service.py`, `tests/test_interfaces.py`, `tests/evaluate_agent_workflows.py`.
- `docs/api-modelling.md`, updated agent instructions and trusted CI workflow.
- `.scl/proposals`, `internal/api-model-preview`, `release-candidates/v0.4.0`.

Review hosting configuration before claiming this installation
has an enforced authoritative boundary. An ML-DSA allowed-signers file is optional and stays outside the checkout. Passing tests is technical evidence, not the
missing human approval or host-policy activation.
