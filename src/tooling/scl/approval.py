"""Record the reviewer named on an approved proposal.

A commit requires approve_change. The reviewer identity is stored with the
receipt and the file map. A detached SSH signature is optional. Set
SCL_ALLOWED_SIGNERS, outside the checkout, when a host wants that check.
The service never loads a private key.
"""
from __future__ import annotations

import os
from pathlib import Path
import subprocess
import tempfile

from scl.contracts import ServiceError
from scl.domain import canonical

NAMESPACE = "scl-iomr-v1"


class ReviewerApproval:
    def __init__(self, allowed_signers: Path | None = None):
        self.allowed_signers = allowed_signers.resolve() if allowed_signers is not None else None

    @property
    def signature_required(self) -> bool:
        return self.allowed_signers is not None

    def verify(self, payload: dict, approval: dict) -> None:
        identity = approval.get("identity") if isinstance(approval, dict) else None
        if not isinstance(identity, str) or not identity.strip():
            raise ServiceError("approval.invalid", "Supply the reviewer identity.")
        if identity != payload.get("reviewer"):
            raise ServiceError("approval.invalid", "Reviewer identity differs from the reviewed candidate.")
        signature = approval.get("signature") if isinstance(approval, dict) else None
        if not isinstance(signature, str) or not signature.strip():
            if self.allowed_signers is not None:
                raise ServiceError("approval.invalid", "This host requires a detached SSH signature of the approval payload.")
            return
        if self.allowed_signers is None or not self.allowed_signers.is_file():
            raise ServiceError("approval.unavailable", "Set SCL_ALLOWED_SIGNERS outside the checkout to verify a detached signature.")
        if len(signature) > 20000:
            raise ServiceError("approval.invalid", "Detached signature exceeds the size limit.")
        with tempfile.TemporaryDirectory(prefix="scl-verify-") as temp:
            path = Path(temp) / "approval.sig"
            path.write_text(signature, encoding="utf-8")
            try:
                checked = subprocess.run(
                    ["ssh-keygen", "-Y", "verify", "-f", str(self.allowed_signers),
                     "-I", identity, "-n", NAMESPACE, "-s", str(path)],
                    input=canonical(payload), capture_output=True, timeout=15)
            except (OSError, subprocess.TimeoutExpired) as exc:
                raise ServiceError("approval.unavailable", "OpenSSH signature verification is unavailable.") from exc
        if checked.returncode:
            raise ServiceError("approval.invalid", "Signature is invalid or the reviewer is not trusted. Sign the current approval payload again.")


def verifier_from_environment(root: Path) -> ReviewerApproval:
    setting = os.environ.get("SCL_ALLOWED_SIGNERS", "").strip()
    if not setting:
        return ReviewerApproval()
    path = Path(setting).resolve()
    if path.is_relative_to(root.resolve()):
        raise ServiceError("approval.trust", "Allowed signers must be administered outside the agent checkout.")
    return ReviewerApproval(path)
