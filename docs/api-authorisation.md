# API architecture authorisation

## Task provenance

Graham's implementation instruction of 13 November 2026 authorises engineering an
API-driven IOMR architecture in gellsmore-svg/SCL, based on current main, including
implementation, tests, documentation, self-modelling and a pull request. This capture
is an agent-written summary of that instruction, not model approval or release
approval. New interpretive design decisions remain proposals until reviewed.

## Governed model mutation

The requested model service must govern additions, updates, legal relationships,
retirement, evidence, lifecycle and traceability. MCP and CLI must share that service.
Canonical JSON is persistence, not the ordinary AI authoring interface.

## Complete validation

Every proposed transaction must be evaluated against the complete candidate graph
before authoritative integration. Invalid candidates must leave canonical state unchanged.
Existing metamodel, evidence, participant, step, refinement and traceability rules remain.

## Human authority and provenance

Technical validation is not human approval. AI inferences must remain proposals until
an authorised review, preserving original authorship, inference, evidence and changes.
The agent must not fabricate human approval or a release green light.

## Transaction consistency

Stale revisions must be rejected. Failed writes must be recoverable without silently
leaving partial canonical state. Generated documents must accompany integrated changes.

## Agent usability

Agents must discover focused context, reuse existing model identities and propose
common semantic operations with few calls. Diagnostics must support correction and retry.
Filesystem filenames must not be required knowledge for normal modelling.

## Independent acceptance boundary

Unsupported direct edits must fail the available authoritative acceptance boundary.
A forgeable marker or branch-controlled CI evidence is insufficient. Local filesystem
access and hosting limitations must be stated accurately.

## Current boundary

Canonical model JSON, generated traceability, and the question register may be read directly. Authoring writes go through `ModelService`. `approve_change` records the reviewer identity for one exact candidate. A detached ML-DSA signature is optional. Set `SCL_ALLOWED_SIGNERS` outside the checkout to require one. The service verifies that signature and holds no private key. File and revision digests are SHA-256. The service does not encrypt model contents. Local filesystem access remains. Trusted CI detects an unreviewed canonical transition. It does not remove that access.
