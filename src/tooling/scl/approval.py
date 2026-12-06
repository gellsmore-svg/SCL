"""Record the reviewer named on an approved proposal.

A commit requires approve_change. The reviewer identity is stored with the
receipt and the file map. No signing key is used.
"""
from __future__ import annotations

from scl.contracts import ServiceError


class ReviewerApproval:
    def verify(self, payload: dict, approval: dict) -> None:
        identity = approval.get("identity") if isinstance(approval, dict) else None
        if not isinstance(identity, str) or not identity.strip():
            raise ServiceError("approval.invalid", "Supply the reviewer identity.")
        if identity != payload.get("reviewer"):
            raise ServiceError("approval.invalid", "Reviewer identity differs from the reviewed candidate.")


def verifier_from_environment(root) -> ReviewerApproval:
    del root
    return ReviewerApproval()
