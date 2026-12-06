# API tooling in the candidate kit

The kit contains the standalone consumer validator and the complete `scl` and
`cairn_core` Python packages. Python 3.11 or later is required.

Run `python3 imk --root PROJECT api get_context` from the kit. The project must have
an `imk.json`, a supported metamodel and an existing valid IOMR graph. Use
`api get_api_schema --json '{"operation":"add_requirement"}'` for exact input fields.

MCP is optional: install `mcp>=2.3,<3`, put `src/tooling` on the Python path, and run
`python3 -m scl.mcp_server --root PROJECT`. It uses local stdio.

The living package depends on `mldsa`. Normal agents propose through the API.
Integration requires `approve_change` with a reviewer identity, then `commit_change`.
A detached ML-DSA signature is optional when `SCL_ALLOWED_SIGNERS` is set outside
the checkout. The signature is standard base64 of raw ML-DSA over the canonical
approval payload, context `scl-iomr-v1`. Use ML-DSA-65. Canonical model files may
be read directly. Authoring writes go through the service. Required trusted CI and
protected branches must be configured by the consumer's administrators. The API
does not remove local filesystem privileges. File and revision digests are SHA-256.
