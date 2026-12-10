# Projection rebaseline decision packet

SCL PR #101 reproduced the add-only projection patch's mixed line endings and misleading diagnostic for an existing unusable projection. The two commits on the Codex development branch preserve the independent probes and corrections with their original authorship. The planner still refuses changes to pinned context identity and requires independent consideration of all compatible pins. [Independent review](https://github.com/gellsmore-svg/SCL/pull/101)

`imk --root PROJECT api review_projection_rebaseline` produces a revision-bound packet. It binds the model identity and revision, exact old and proposed metamodel bytes, sorted foundations, each reference and its archived content, and the respective local and composed context digests. It compares every resolved view field and discloses incomplete views separately. The projection lists meaning and operational fields for a reviewer to examine. Supplying the packet again checks its exact reproducibility without granting authority.

The real Relational Substrate rehearsal ran against Slice 1 at `97fe478627903a1e77ff773db97d14da41f93cf6`. Four existing archives resolved and every context had differences limited to the identity and local-revision digests. The service marked the views incomplete, so this does not establish full semantic equivalence. The compatible book reference and the three exact references require decisions. The 447-operation semantic review input still meets `projection.missing` and the actual projection planner still stops at `metamodel.pin_semantics`. [Substrate author review](https://github.com/gellsmore-svg/Relational-Substrate/pull/25)

## Owner choices

A separate exact mapping preserves existing archived identities and lets the owner review compatibility and local-projection meaning independently. It needs an authenticated decision and a replay contract before SCL can enact it. Treating hash changes as incidental would make present equality depend on a reviewer-selected exclusion. Projection-independent future identities need a distinct protocol and a transition for already verified history. The packet gives reviewable evidence for these choices and leaves pin mappings, authority and commit behaviour under the existing conservative policy.

The hosted authoritative workflow remains governed by the owner's GitHub policy decision. [Hosted gate issue](https://github.com/gellsmore-svg/SCL/issues/68)
