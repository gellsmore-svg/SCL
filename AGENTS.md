# Working on SCL

SCL keeps one governed model of why work exists, what it should achieve, and what constrains it. It is useful by itself. [Abigail](https://github.com/gellsmore-svg/Abigail) and
[Jethro](https://github.com/gellsmore-svg/Jethro) are among its present or intended consumers.

Read [BUILD-NEXT.md](BUILD-NEXT.md) for the current direction. It is the only one. [`docs/history/`](docs/history) holds earlier
directions, which explain decisions and give no instructions.

## Principles

- The service is the way to change a model. Validation shows structure, not that a claim is true.
- Record who approved what as it happened. Never present an AI review as a human one.
- Start from the latest `main` and open a pull request. Graham decides merges to `main`. Do not force-push or reset others' work.
- Change the product model only through SCL's model service. Never claim an approval that nobody gave.
- Say what was really run, and keep failed attempts. Add no unattended work or recurring model cost without being asked.

## Modelling and checks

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
