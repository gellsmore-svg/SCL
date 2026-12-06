# Upgrade

0.1.0 is the first release. 0.2.0 adds a copied-release check. 0.3.0 is the next.

A project on 0.2.0 moves forward by copying `releases/v0.3.0` and reading `UPGRADE_FROM_v0.2.0.md` inside that folder. Set `iomrVersion` to 0.3.0 when the project uses named process export, bind checks, or proposals.

0.2.0 manifests remain valid. Historical kit bytes stay pinned to their own source snapshot.

The living 0.4.0-rc.1 candidate replaces direct slice integration with the governed model service. `approve_change` records a reviewer identity. A detached ML-DSA signature is optional and is required only when `SCL_ALLOWED_SIGNERS` names a file outside the checkout. Read [API modelling](api-modelling.md) for the current steps. The prepared kit under `release-candidates/v0.4.0` is a frozen snapshot of an earlier candidate. Historical kit bytes stay pinned to their own source snapshot.

`iomr-evolved` 2.1.0 is an experimental candidate in the living tree. It is not a release. A 2.0.0 project remains valid. Adopting 2.1.0 is a reviewed edit of `imk.json` and `metamodel.json` together. `plan_metamodel_migration` reports that edit and does not write it.
