# SCL development

Use `.kiro/skills/intent-modelling/SKILL.md` for modelling work. Discover the service
with `./imk api get_context`; use the MCP `scl_*` tools when available. Canonical model
JSON and generated documents may be read directly. They are not ordinary authoring
surfaces. Writes go through the service.

Run `python3 validate-framework.py`, `./imk validate --strict` and
`python3 -m unittest discover -s tests -v`. Install `.[mcp,pq]` and run the same tests to
include the real MCP contract, the stdio tests, and the ML-DSA signature tests.
Existing release snapshots are immutable.

Human model approval and human release approval are separate. `approve_change`
records the reviewer identity. A detached ML-DSA signature is optional when
`SCL_ALLOWED_SIGNERS` is set outside the checkout. Most reviews do not use a key.
File and revision digests are SHA-256. The service does not encrypt model contents.
Review changes to the service and trusted CI as changes to trusted code.
