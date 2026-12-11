# The Relational Substrate migration blocker, in plain English

10 December 2026 (M2.7). This was measured with the actual SCL service on
a disposable copy of the real RS model (RS `97fe478`). No canonical file
was changed and nothing was approved.

## What a "pin" is and what it does today

An RS *realisation* (the book, the research, verification, delivery) refers
to the shared *foundation*. A **pin** on that reference says: "when you read
the foundation for this realisation, show it as it was at revision X, not as
it is now". SCL's requirement `requirement-realisation-pins` asks for exactly
that, so that one realisation's view does not change silently when another
edits the foundation.

Two facts matter:

1. **SCL has retired pin authoring.** Its own test helpers say: "Pins are no
   longer authored and foundation snapshots are no longer minted" (#69). RS
   still holds four *legacy* pins from the earlier format.
2. **None of RS's four pins can be read today.** Reading the foundation
   through any pinned realisation returns `revision.partial`: the old
   snapshot lacks relationships and later fields, so no historical view comes
   back. The pins currently deliver nothing.

## Why RS is stuck

- RS's schema file lacks a `semantic_projection` section, so the whole model
  is invalid (`projection.missing`).
- While the model is invalid, **every** proposal is invalid. That includes
  an ordinary reviewed edit to remove or change the pins (measured: the
  unpinning proposal fails with `projection.missing`).
- The only route to add the section is the governed projection patch (PR
  #100). It refuses because of the pins (`metamodel.pin_semantics` on
  `realisation-book`), even though the pins it is protecting already return
  nothing.

The result is a deadlock: RS cannot make any model change at all.

## The options, measured on the actual RS copy

| Option | What happens | Verdict |
| --- | --- | --- |
| A. Current behaviour (PR #100 `ea52280`) | Planner refuses: `pin_semantics` on `realisation-book` | Deadlock |
| B. Replace the schema with the shipped 2.1.0 (impact check only; there is no governed route for this today) | `validate_model` clean; the 443-operation Slice 1 input is **valid**; the pinned reads are **unchanged** (still `revision.partial`) | Works, but it is a wholesale schema swap with no governed path |
| C. Ordinary reviewed edit to unpin, then the patch | The unpinning proposal is itself invalid (`projection.missing`) | Impossible while deadlocked |
| **D. Candidate on `claude/m27-unresolvable-pins`:** a pin that is unresolvable *before and after* the patch does not block it, and the plan names it | Planner offers the add-only patch and lists all four pins as `unresolvable_pins`. Preview valid, synthetic commit `ec45a60e…`. `validate_model` clean. **Pinned reads identical before and after.** Trusted replay accepts the transition. A byte-identical hand edit is still **rejected**. The 443-operation input is **valid** (`3c11df3a…`) | **Smallest change that removes the deadlock without weakening anything that works** |

Option D's rule in one sentence: **a patch cannot change what a pin
resolves to if the pin resolves to nothing both before and after.** A pin
that *does* resolve keeps today's full protection. The PR #100 tests pass
unchanged, and a new test shows that a pin which would *start* resolving
differently is still refused. The full SCL suite passes (321 tests).

## Small before and after example (from the measurement)

- **Before:** reading `foundation-relational-substrate` for the *book* gives
  an error, `revision.partial`. Any proposal, for example the Slice 1 input,
  fails with `projection.missing`.
- **After option D:** reading the foundation for the book gives the same
  error, `revision.partial`, so nothing changed for the pin. The Slice 1
  input validates with 0 findings.

## What this does not need

- No signatures, dual approval, permanent identities or a special migration
  protocol.
- Ordinary review of the one patch proposal, through the existing
  propose, approve and commit path, is enough. The trusted replay already
  rejects unreviewed edits.

## Decisions for the owner (only these)

1. **Accept option D's rule**, that unresolvable legacy pins do not block
   the projection patch, or keep the current refusal.
2. **What to do with the four legacy pins afterwards.**
   - Leave them: they are harmless but read nothing.
   - Remove them by an ordinary reviewed edit: references then follow the
     foundation by stable identity, which is the shipped 2.1.0 meaning.
   - Re-establish a working historical reference by a later ordinary
     change, if a realisation really needs a frozen view. Nothing in current
     RS use needs one, since every pinned read already fails.

Option D does not choose among these, and nothing is destroyed. History,
receipts and the pins themselves stay exactly as they are.
