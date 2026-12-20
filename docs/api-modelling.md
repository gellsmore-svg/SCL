# API-driven IOMR modelling

The model is a semantic graph governed through `ModelService`. JSON remains its
storage format. CLI and MCP call the same `execute(operation, **parameters)` boundary.
The service supports Python 3.11 or later. `pip install -e .` installs `mldsa`, which verifies an optional ML-DSA signature. MCP is an optional official Python SDK dependency. The `pq` extra (`cryptography` 48 or later) is for tests that create signatures.
HTTP, databases, remote identity providers and an execution runtime are not implemented. The service does not encrypt model contents. File and revision digests are SHA-256.

## Architecture

- `domain.py`: isolated candidate changes, semantic helpers, impact traversal and
  complete structural validation using the existing IOMR validator.
- `service.py`: discovery, proposal lifecycle, validation, approval and integration.
- `storage.py`: `Storage` protocol and `JsonStorage`; project paths, stable file
  ownership, revisions, proposals, receipts, locking and recoverable writes.
- `approval.py`: records the reviewer identity. A detached ML-DSA signature is optional when `SCL_ALLOWED_SIGNERS` is set outside the checkout. The service verifies only and does not hold a private key.
- `cli.py` and `mcp_server.py`: interface adapters without independent mutation rules.
- `governance.py`: read-only trusted CI verifier for reviewed canonical transitions.

Canonical model JSON, generated traceability, role narratives, and `meta/open-questions.md` may be read directly. Authoring writes go through the service. Direct modification of those files is unsupported.

`iomr-evolved` 2.0.0 remains supported. `iomr-evolved` 2.1.0 is an additive
experimental candidate for a project that sets both `imk.json` and its
`metamodel.json` to that version. It is not a release approval. The framework
self-model stays 2.0.0. Read [Metamodel 2.1.0](metamodel-2.1.0.md). This is not
a generic arbitrary metamodel interpreter. Record types, legality, refinement,
traceability, participants, evidence and status rules retain their existing meanings.

## Install and discover

```sh
python3 -m pip install -e .
scl --root /path/to/project api get_context --json '{"query":"override","limit":5}'
# Repository launcher and historical alias are retained:
./imk api get_model_revision
```

Install MCP separately:

```sh
python3 -m pip install -e '.[mcp]'
scl-mcp --root /path/to/project
# Equivalent startup:
python3 -m scl.mcp_server --root /path/to/project
```

MCP SDK 2.3.x is the verified baseline (`mcp>=2.3,<3`). Server transport is local stdio.
For Claude Desktop or another host using `mcpServers`:

```json
{"mcpServers":{"scl":{"command":"/path/to/venv/bin/scl-mcp","args":["--root","/path/to/project"]}}}
```

For Kiro, use the same entry under `mcpServers` in its MCP configuration. For Codex:

```toml
[mcp_servers.scl]
command = "/path/to/venv/bin/scl-mcp"
args = ["--root", "/path/to/project"]
```

For CLI parameter schemas, call `imk api get_api_schema --json '{"operation":"add_requirement"}'`.

Use the absolute executable in the installed environment. MCP discovery supplies named
tools, descriptions, input and output schemas and read/write annotations. Without MCP,
`imk api OPERATION --json '{...}'` exposes identical service contracts. Use `--json -`
for stdin, or `--json @request.json` for a coherent request stored outside canonical arrays.

## Project configuration and compatibility

To start a new project, run `imk api bootstrap_project --json '{"model_id":"my-product"}'` in an
empty directory (or pass `--root`); MCP exposes the same `scl_bootstrap_project`. Optional
`model` (default `knowledge`) and `metamodel_version` (`2.0.0` or `2.1.0`, default `2.1.0`). It
writes `imk.json`, the shipped metamodel, empty `nodes`/`relationships` arrays and
`meta/open-questions.md`, then returns the initial `model_revision` and a validation result. It
writes no canonical record, and refuses an existing project, a non-empty model directory, an
existing register or an unsafe path, with nothing written.

It also writes a `.gitattributes` that marks SCL-managed files `-text`. The model revision,
receipts and trusted replay hash raw bytes, so a checkout that converts line endings
(`core.autocrlf=true`, some archive or CI tooling) would otherwise see a different revision and
every open proposal as stale. An existing `.gitattributes` is never edited: the result's
`line_endings.add` holds the lines to add yourself. An existing project adds the same lines in an
ordinary commit; `.gitattributes` is not part of the model revision, so no SCL review is needed.
If `imk.json` later moves the generated documents, update the matching lines. The first `propose_change` uses the
returned revision.

Generated documents default to `TRACEABILITY.md` and `docs/REQUIREMENTS-*.md`. A product
repository can place them elsewhere with `"generated": {"traceability": "model-docs/TRACEABILITY.md",
"requirements": "model-docs/roles"}`. Commit, preview, regenerate, drift checks, protection and
the trusted replay all use that layout. A path outside the project, inside the model, `meta/`,
`.scl/` or `.git/`, or over a declared source is refused with `storage.path`. Moving the layout
does not delete earlier generated files; remove them in the same reviewed change.

Existing `imk.json` files continue to work. The `model` location may be project-specific;
metamodel validation now respects it. Canonical `nodes/*.json` and `relationships/*.json`
retain their existing owners and order. New records go to the first sorted canonical file,
or to an explicit destination. Default filenames are used only when a directory is empty.

```json
{
  "metamodel":"iomr-evolved", "metamodelVersion":"2.0.0", "model":"knowledge",
  "sources":[{"alias":"brief","ref":"2026-11-13","path":"docs/brief.md"}],
  "storage":{"nodes":"knowledge/nodes/domain.json","relationships":"knowledge/relationships/graph.json"},
  "expect":[]
}
```

All managed paths must be inside the project and free of symlinks. No SCL project id is
assumed. A source must exist locally; `declare_source` adds its declaration as a reviewed
change. Once sources exist, all chain records require evidence, as before. Changing
already-declared source content changes the revision. Use a new source version/alias
in a proposal instead of editing evidence behind previously reviewed records.

The root project must already contain a valid model and metamodel; this release does
not invent a project's initial intent. Existing consumer `consume.py` kits, version
discovery, exports, Cairn checking, skills and strict framework checks remain supported.
A project declaring a skills registry must pass it. Framework checkouts also retain
framework and behaviour gates on candidate integration; consumers need no release folders.

## Common operation: add a Requirement

Discover the parent and revision with `get_context`, `find_records`, `get_record` or
`get_trace`. With a known Model and revision, one authoring operation suffices:

```json
{
  "parent_id":"model-plan-override",
  "expected_revision":"REVISION_FROM_CONTEXT",
  "record":{
    "name":"Preserve override reason",
    "description":"The system SHALL retain the reason entered for each override.",
    "metadata":{
      "basis":"inferred",
      "inference":"Reason retention appears necessary to explain the recorded override.",
      "acceptance":"Given an override with reason R, when retrieved, then its reason equals R.",
      "evidence":["brief:docs/brief.md#Override reasons"]
    }
  }
}
```

Send this to `scl_add_requirement` or `imk api add_requirement`. The response includes
`proposal_id`, `proposal_revision`, `validation_status`, findings, affected identities,
impact, generated filenames and a review payload. The generated id is
`requirement-preserve-override-reason`; a `specifies` link is created automatically.
Duplicate names/ids produce a reuse diagnostic rather than silently creating alternatives.

## Complete interaction in one proposal

Use existing Intent/Outcome/participant identities when they fit. `related_changes`
allows required coverage to be added in the same transaction:

```json
{
  "parent_id":"outcome-overrides-explained",
  "expected_revision":"REVISION_FROM_CONTEXT",
  "participants":["actor-dispatcher","system-planning-ui"],
  "record":{
    "name":"Explain override", "description":"A dispatcher records the reason for an override.",
    "interaction":["human-system"],
    "steps":[{"from":"actor-dispatcher","to":"system-planning-ui","message":"override reason"}],
    "metadata":{"basis":"inferred","inference":"Proposed interaction for review.","evidence":["brief:docs/brief.md#Override reasons"]}
  },
  "related_changes":[
    {"op":"add_record","record":{
      "id":"requirement-override-reason","type":"Requirement","name":"Override reason",
      "description":"The system SHALL store the reason.",
      "metadata":{"basis":"inferred","inference":"Constraint inferred from the interaction.",
        "acceptance":"Given R, when stored, then R can be retrieved.","evidence":["brief:docs/brief.md#Override reasons"]}
    }},
    {"op":"add_relationship","relationship":{
      "type":"specifies","from":"requirement-override-reason","to":"model-explain-override",
      "rationale":"The reason constraint specifies the override explanation interaction."
    }}
  ]
}
```

Send this to `scl_add_model`. New participants can also be `add_record` entries in
`related_changes`. A general `propose_change` takes `title`, `changes`, `expected_revision`,
optional `origin` (`ai-inferred` by default) and an `author` claim. Names are claims, not
credentials. All changes require review, including those labelled human-authored.

Other operations: `add_intent`, `add_outcome`, `link_records`, `update_requirement`.

## Product sources and the question register

`capture_source` reads a UTF-8 file that is already inside the project, stores that text in the proposal, and on commit writes it under `{model}/sources/`. The source declaration then points at that captured copy and keeps `captured_from` as the original path. Evidence cites the captured path. The original file is not deleted. The copy is the complete file, up to 32 MB, including its original line endings.

`add_question` compiles one question into `meta/open-questions.md`, the only register. Each question has the eleven fields `ID`, `Question`, `Context`, `Raised by`, `Date raised`, `Status`, `Risk Level`, `Owner`, `Blocks`, `Resolution`, and `Evidence`. Omit `ID` to allocate the next `OQ-` number. `update_question` revises one existing question and cannot change its ID. `list_questions` reads the register. A product model's validation looks for a second register only inside its SCL project (`meta/` and the model directory), so a repository may keep unrelated documents named `open-questions*.md` elsewhere. The SCL framework repository itself keeps the stricter repository-wide rule.

`validate_model` checks the metamodel, the IOMR graph, and that register. It does not require the SCL release layout. `validate --strict` remains the framework check and still halts when the skill registry is missing. A question or a captured source is still a proposal until a reviewer records approval with `approve_change`.
General updates use `{"op":"update_record","id":"...","patch":{...}}`. Metadata is
merged one level; lists and other fields are replaced. Id and type are immutable.
`remove_relationship` requires `id` and a reason of at least 20 characters.
`retire_record` requires `id`, `superseded_by` and a meaningful reason; it preserves
both records and adds a same-type `supersedes` link. Retired records cannot be edited.

## Validation, lifecycle and errors

Lifecycle: proposed → approved → committed, or proposed/approved → rejected.
Validation is computed each time, independently of lifecycle. `get_proposal` reads the
stored content; `preview_change`/`validate_proposal` evaluate the full candidate graph.
Record `status` is an optional informational taxonomy label, not a lifecycle or approval gate.
Omit it by default; it is preserved as supplied, and can be removed with a null status patch.
An active entity applies according to its meaning, scope and explicit constraints regardless of its label.
Do not refuse to reason about or implement an applicable entity because it has no label or is under review.
Existing labels remain readable; work-in-progress, under-review and deprecated are also descriptive labels.
The reserved legacy marker `retired` is set only by explicit `retire_record`, not by labelling.
Inferred records are projected as `derived` for candidate validation, without giving them approval.
Actual proposal and release governance, evidence and explicit gaps remain separate.

Provenance records original basis/status, inference, evidence, author claim, origin,
previous record digest, proposal/change identities and reviewer. Existing
history is retained on later modification. The reviewer identity and exact file maps
live in the committed proposal's receipt. A human-authored label never grants
permission by itself.

Every response has `status`, `model_revision`, `findings`, `retryable`, `data`.
Successful draft storage can have `status: ok` with `data.validation_status: invalid`;
read `data.validation_findings` before seeking approval. Commit and approval failures
use top-level findings and CLI exit 1. Error rule identifiers reuse structural rules
such as `rel.legality`, `trace.reach-intent`, `ref.evidence`, `model.participants`.
New rules include `revision.conflict`, `proposal.conflict`, `approval.required`,
`approval.invalid`, `storage.busy`, `governance.unsigned`.

`update_proposal` replaces the change list and requires `expected_proposal_revision`
and current `expected_revision`. It removes approval. Use it to rebase after another
transaction commits, revalidate and request fresh review. A material change clears
approval. Restoring the approved flag by hand does not commit the new candidate.

Proposal IDs are content-derived: repeated identical creation returns the same proposal.
A stored proposal with the same id but different changes, or a rejected or committed proposal, is `proposal.conflict`.
Repeated commit verifies its receipt and the live tree against the reviewed file map, and reports `already_committed` when they match; it does not reapply.
Rejected/committed proposals cannot be reopened. `reject_proposal` records a caller
withdrawal, not a review decision. `approve_change` is the review record.

## Approval

1. Call `preview_change` with `proposal_id` and the reviewer identity.
2. Read the proposed records, findings, evidence and affected dependencies.
3. Call `approve_change` with `proposal_id`, `identity`, and `expected_revision`.
4. Call `commit_change` with `proposal_id` and `expected_revision`.

The receipt stores the reviewer identity, proposal digest, prior revision and the
before/after file-hash maps, including canonical files, metamodel configuration,
declared source bytes and generated documents. Approval is cleared when the proposal
changes.

A detached ML-DSA signature is optional and is more than most reviews need. Leave
`SCL_ALLOWED_SIGNERS` unset and omit `signature`. When that variable names an
allowed-signers file outside the checkout, `approve_change` also requires
`signature`: standard base64 of a raw ML-DSA signature over the canonical
`approval_payload` bytes. The context string is `scl-iomr-v1`. Use ML-DSA-65.
ML-DSA-44 and ML-DSA-87 are also accepted. Each allowed-signers line is one
identity, one algorithm, and the raw public key:

```
reviewer@example.org mldsa65 BASE64_RAW_PUBLIC_KEY
```

A reviewer signs with a FIPS 204 implementation and keeps the private key.
With `cryptography` 48 or later, an `MLDSA65PrivateKey` produces the field
`base64.b64encode(private_key.sign(canonical_bytes, b"scl-iomr-v1")).decode()`.
The service verifies that signature and does not sign. Trusted CI passes
`--allowed-signers` only for a host that chose this check. A signature without
that file is not accepted. File and revision digests remain SHA-256.

## Authoritative boundary and hosting setup

MCP is not a security boundary. A process with unrestricted checkout access can edit
files, replace service code or change its environment. Local locks do not stop it.
For real isolation, run an installed/pinned service under a separate OS identity
and restrict canonical paths to that writer.

For Git acceptance, require `IOMR authoritative boundary / signed-model-transition` on
the protected branch. The included GitHub `pull_request_target` workflow executes only
base-branch code against candidate files as data. It never imports or executes candidate
Python. Protect workflow/service/policy changes with human review, dismiss stale
approvals, require the branch to be current, and prevent bypass/direct pushes.

This checker cannot validate itself using code absent from its base. A maintainer
reviews that bootstrap and activates the required check. No branch-protection
settings are silently changed by installation.

GitHub's default event policy for public repositories began blocking
`pull_request_target` on 2 December 2026. In SCL, runs 47797584536 and
47806172611 ended in `startup_failure` with zero jobs. Under **Settings → Actions
→ Policies**, the repository administrator can create an active event policy
that allows `pull_request_target` for `.github/workflows/iomr-governance.yml`
only. Inspect policy insights, trigger a new run and verify that the trusted
job starts before making it required. Keep the remaining workflow permissions
at their existing read-only scope.
[GitHub workflow execution policies](https://docs.github.com/en/actions/how-tos/administer/control-workflow-execution)

Without these hosting controls, the checker is available but not a mandatory acceptance
boundary. It detects bypass; it does not make local direct writes impossible.

The ordinary GitHub/GitLab test jobs are regression checks, not independent trust.
GitLab needs a protected CI-policy project or external required check that pins SCL and
supplies base and candidate trees. `docs/ci/gitlab-trusted-model.yml`
is the verifier job template; including an editable MR copy is insufficient. GitLab
hosting policy is not configured by this implementation.

Trusted CI verifies a continuous reviewed chain from the protected base to the candidate
snapshot, checks proposal digests, replays the reviewed operations using trusted domain code
in a fresh data-only workspace, and validates the full final graph and generated docs.
It preserves the base journal prefix and checks each appended entry against
trusted replay. Classification extensions must reproduce their stored
documents and the candidate's final classification file.
Use the same trusted service version for authoring and verification; change trusted rendering
code through a separately reviewed code update before relying on changed outputs.
Forged receipt JSON, changed canonical files, changed evidence and changed generated docs
cannot pass this check without a matching reviewed receipt. Non-model code changes still
need normal protected human review because they can affect future trusted behaviour.

## Add a missing 2.1.0 semantic projection

Call `./imk api plan_metamodel_migration` on the consumer checkout. For a
customised 2.1.0 metamodel with no `semantic_projection` member,
`data.projection_patch` gives the allowlisted change or compatibility findings.
The planner is read-only.

Submit the returned `change` as the sole operation in `propose_change`. Supply
the current model revision. Review `foundations` and compare the exact old
and new `metamodel.json` SHA-256 digests with the preview's approval payload.
The service inserts only the shipped projection and preserves the exact
bytes of the existing schema members, records, attributions, warrants,
pins and archives.
It reports unclassified fields, divergent aliases and invalid epistemic
shapes through normal candidate validation.

An exact pin proceeds only when the resolved context, including its identity,
is equal on both sides. A compatible pin needs separate review because the
old model lacks the projection needed to establish equivalent comparison.
An existing projection, including a malformed one, requires separate review.

After review, use `approve_change` and `commit_change`. The receipt and
chronology entry cover the patch. An interrupted commit restores the
previous bytes. A published patch requires trusted CI with this operation
already available in the protected base. Suspending that check would remove
the authority boundary.

## Transactions and recovery

Revisions hash managed file paths and bytes, including relevant configuration/evidence
and generated artifacts. They are not Git commit SHAs. Different filesystems preserving
the same bytes yield the same revision. Optimistic revision checking and an OS lock
serialize cooperative service writers. POSIX read operations share a read lock; Windows uses an exclusive lock. Separate callers cannot silently overwrite updates.

The JSON adapter prepares records and documents in memory, writes an undo journal, then
atomically replaces individual files. If any replacement fails, it restores the prior
files, proposal state and documents. After process interruption, the next service operation
rolls back a remaining journal before reading. Recovery failure is reported, never ignored.
Do not delete a pending journal. Use a service read, such as `get_model_revision`, to trigger
recovery after restoring disk space/permissions; if recovery still fails, keep the checkout
out of publication and restore a known-good Git commit into a clean worktree.

This is **recoverable multi-file persistence, not filesystem-wide atomicity**. Legacy
readers that ignore the lock can observe files during replacement. Filesystem durability
and network filesystem lock semantics are platform-dependent. Use local filesystems and
publish the complete model/proposal/receipt/docs in one Git commit, then a normal guarded
ref update. The service does not auto-commit unrelated repository work or push to Git.

For exceptional migration/recovery, use a clean trusted checkout and `import_slice` or
explicit proposal changes, validate, obtain review and integrate. Do not forge receipts
for hand edits. Source replacement or arbitrary storage-layout migration is not exposed
as a normal mutation operation; establish a reviewed new baseline with hosting administrators
when it cannot be expressed as supported changes. That is an explicit trust-root migration.

## Legacy and generated artefacts

`integrate_slice()` now raises `approval.required`; this intentional incompatibility closes
an unsafe writer. Cairn proposal generation and legacy slice reading remain available.
`import_slice` brings a legacy slice into the service; incomplete traceability/participants
must be completed before approval. Slice files remain as legacy draft history, excluded
from canonical loading. Do not include duplicate integrated legacy slices in exports.

Every successful commit regenerates traceability and all role narratives, removes obsolete
appendices, and stores them with the model transaction. Standalone exports remain read-only;
`regenerate` remains a repair command for existing workflows. Trusted CI rejects unreviewed
changes to generated artifacts even if normal local commands can write them.

### Coherent proposal capacity

A proposal may contain up to 10,000 change operations, including replacement of an existing proposal. The CLI/MCP input schema and domain normalization share this finite resource ceiling; the existing 40 MB service request guard remains independent. This is not a recommendation to split a coherent model at an arbitrary small operation count, nor a claim that every maximum-size graph can be processed within a particular time. Review, optimistic revision checks, full-candidate validation and atomic publication remain mandatory. Measure large graph preview and commit performance separately.
