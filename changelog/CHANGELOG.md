# 0.4.0-rc.1 — pending human approval

Added shared semantic service, CLI/MCP adapters, full-candidate validation, reviewer-identity approval with an optional ML-DSA signature, provenance, revision checks, recoverable JSON transactions and trusted publication verification. Direct integrate_slice is intentionally disabled. Existing exports, Cairn proposals and historical release kits remain supported.

# Changelog

## Unreleased

Check and propose validate a Cairn document with the vendored `cairn_core` package. A consumer can extend or override that validation model. The commands do not import Deborah. The 0.3.0 release kit is unchanged.

Process-level binds, proposal identity, release path checks, and the copied kit's skill registry now fail closed.

A product can capture a UTF-8 source into its model, compile an open question into `meta/open-questions.md`, and validate that model without the framework release layout.

A captured source is the complete UTF-8 file, up to 32 MB, so a large research table is not split or truncated. Line endings are kept as they are in the file.

An experimental `iomr-evolved` 2.1.0 candidate adds foundation, realisation, domain and linkage records, dependency impact, validation scopes, a consumer classification file, and optional epistemic metadata. It is not a release. 2.0.0 projects remain valid. The 0.4.0 candidate kit was not rebuilt.

`approve_change` records a reviewer identity. A signing key is not required. Commit still requires that approval, the current revision, and a valid candidate. Receipts still bind the reviewed file map.

An agent may read the canonical model files and generated documents directly. Authoring writes still go through the service.

The optional detached signature is ML-DSA (FIPS 204). Ordinary `approve_change` records the reviewer identity. Set `SCL_ALLOWED_SIGNERS` outside the checkout when a host wants the signature check. Accepted public keys are `mldsa44`, `mldsa65`, and `mldsa87`. File and revision digests remain SHA-256.

Living guides describe that approval path. Generated traceability and the bytes inside frozen kits stay as they are. The 0.4.0 candidate notes point at those living guides.

Impact reports keep explicit dependants for an internal change, list affected, invalid and unknown separately, and do not call an affected domain unaffected. A missing mandatory classification assignment fails validation. Classification writes stay on `classification.json` or under `classification/`, and reject aliases of protected paths. Moving a record into or out of foundation authority requires `foundation_change`. That flag still does not approve the change.

A 2.1.0 foundation-contract change stores `revisions/<sha256>.json`. `get_record` can read that pin, and a missing pin is an error rather than the live record. Compatible impact uses the stored contract when it exists. Linkage endpoints may be owned records, and `validate_scopes` reports the derived domain surface. A Proposition can carry epistemic metadata, including more than one warrant, without being a Requirement or a Decision. A realisation label scope includes foundation records that realisation references. A recorded reviewer identity is not authentication. OQ-003 through OQ-006 stay open.

A scoped read uses the verified foundation slice for that pin. It does not fill a missing, corrupt or legacy pin from the live foundation, and it does not treat two different foundation revisions as a conflict unless they disagree on one record. Search, get and trace in a requested context use that historical body and those historical edges. A legacy compatible match stays unknown.

A pinned revision is returned only after its SHA-256, envelope and embedded identity match. A symlink path is rejected. The current contract keeps foundation meaning, touching relationships, endpoint authority and cited sources; status and provenance stay outside it. Realisation scope follows `depends_on` unless the realisation sets `context_selection` to `foundation`. A verified pin keeps that historical context. `role` and `applicability` are free strings, and a `contrary` warrant needs grounds. A retired linkage endpoint is reported. The pair check stays opt-in. `tests/historical_harness.py` runs an acceptance check against one resolved revision and is not a general execution adapter. OQ-003 through OQ-007 stay open.

`resolve_collective` can apply an open consumer proposal and named open supplier proposals in memory. The overlay is not written, not approved, and cannot be combined with `as_of`. A supplier proposal that does not match the live provider leaves that source unavailable. Committed files remain the default read.

## 0.3.0

The model can be read as a Cairn process with stable step names. A Cairn document can be checked against requirement ids, and a named process can be proposed as a slice that stays out of the model until a person approves it.

## 0.2.0

A copied release validates a consumer manifest and a small model. Each release kit is checked against its own source snapshot. Validation reads real proposal files, rejects escaped evidence paths, and regenerates documents only through `imk regenerate`.

## 0.1.0

First consumable release. The authoritative model, the validator, role narratives, skill gating, and the release kit are in place. The interpreter contract is partial. Verification roles, canonical tests, and execution adapters are planned.
