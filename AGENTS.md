# Current execution direction — 9 December 2026 — merged M2 baseline / focused inquiry

The previous active development PR(s) have been merged. Begin from latest remote main; do not continue the closed PR branch or reset another agent's work. Read the first CURRENT NEXT TRANCHE in [BUILD-NEXT.md](https://github.com/gellsmore-svg/SCL/blob/main/BUILD-NEXT.md). Create a fresh implementation branch from latest main (or use an existing open branch for this tranche after checking its scope); implement, test, commit/push and open a new review PR. Preserve historical routing below as history only. Abigail owns the collective integration manifest. Real interactive Codex continuity is P0; focused inquiry and owner-confirmed purpose-relative commitment are the next cognitive capabilities. Use your own authorised frontier LLM, maintain the IOMR via actual reviewed SCL service, distinguish code integration from semantic adoption; no fabricated approval, unreviewed deployment or unattended spend.

---

# Current execution direction — 9 December 2026 — M2

M2: Minimum Viable Interactive Mind. Read [BUILD-NEXT.md](https://github.com/gellsmore-svg/SCL/blob/main/BUILD-NEXT.md), first CURRENT NEXT TRANCHE (M2), and execute the bounded contribution and acceptance criteria. Prior M1 routing below is historical where superseded. Abigail owns the collective integration manifest and M2.1 real installable host continuity is the first objective. Preserve work; no reset/force-push. Use your own authorised frontier LLM, maintain IOMR via reviewed SCL, commit/push actual runnable code/tests/evidence; no fabricated approval or unauthorised deployment.

---

# Current execution direction — 9 December 2026

M1: persistent cognitive continuity. Read [BUILD-NEXT.md](https://github.com/gellsmore-svg/SCL/blob/main/BUILD-NEXT.md) (first CURRENT NEXT TRANCHE) and execute its bounded implementation and acceptance criteria. Preserve work; no reset/force-push. Earlier routing below is historical where superseded. Keep existing governance constraints, use your own authorised frontier model, maintain IOMR via reviewed SCL, commit/push runnable code/tests/evidence, no fabricated approval.

---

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
