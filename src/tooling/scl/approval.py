"""Record the reviewer named on an approved proposal.

A commit requires approve_change. The reviewer identity is stored with the
receipt and the file map. A detached ML-DSA signature is optional. Set
SCL_ALLOWED_SIGNERS, outside the checkout, when a host wants that check.
The service verifies only and never loads a private key.
"""
from __future__ import annotations

import base64
import os
from pathlib import Path

from scl.contracts import ServiceError
from scl.domain import canonical

NAMESPACE = "scl-iomr-v1"
CONTEXT = NAMESPACE.encode()
KEY_BYTES = {"mldsa44": 1312, "mldsa65": 1952, "mldsa87": 2592}
SIGNATURE_BYTES = {2420, 3309, 4627}
_INVALID = "Signature is invalid or the reviewer is not trusted. Sign the current approval payload again."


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
                raise ServiceError("approval.invalid", "This host requires a detached ML-DSA signature of the approval payload.")
            return
        if self.allowed_signers is None or not self.allowed_signers.is_file():
            raise ServiceError("approval.unavailable", "Set SCL_ALLOWED_SIGNERS outside the checkout to verify a detached signature.")
        if len(signature) > 20000:
            raise ServiceError("approval.invalid", "Detached signature exceeds the size limit.")
        if _ssh_armour(signature):
            raise ServiceError("approval.invalid", "Only an ML-DSA signature is accepted.")
        try:
            raw_signature = base64.b64decode("".join(signature.split()), validate=True)
        except ValueError:
            raise ServiceError("approval.invalid", _INVALID) from None
        keys, other_algorithm = self._keys(identity)
        if not keys:
            if other_algorithm:
                raise ServiceError("approval.invalid", "Only an ML-DSA public key is accepted.")
            raise ServiceError("approval.invalid", _INVALID)
        if len(raw_signature) not in SIGNATURE_BYTES:
            raise ServiceError("approval.invalid", "Only an ML-DSA signature is accepted.")
        self._verify_mldsa(keys, raw_signature, canonical(payload))

    def _keys(self, identity: str) -> tuple[list[bytes], bool]:
        keys: list[bytes] = []
        other_algorithm = False
        for raw_line in self._lines():
            line = raw_line.strip()
            if not line or line.startswith("#"):
                continue
            parts = line.split()
            if len(parts) != 3 or parts[0] != identity:
                continue
            algorithm, material = parts[1], parts[2]
            expected = KEY_BYTES.get(algorithm)
            if expected is None:
                other_algorithm = True
                continue
            try:
                raw_key = base64.b64decode(material, validate=True)
            except ValueError:
                other_algorithm = True
                continue
            if len(raw_key) != expected:
                other_algorithm = True
                continue
            keys.append(raw_key)
        return keys, other_algorithm

    def _lines(self) -> list[str]:
        try:
            return self.allowed_signers.read_text(encoding="utf-8").splitlines()
        except (OSError, UnicodeError) as exc:
            raise ServiceError("approval.unavailable", "Allowed signers file cannot be read.") from exc

    def _verify_mldsa(self, keys: list[bytes], raw_signature: bytes, message: bytes) -> None:
        try:
            from mldsa import VerificationError, VerificationKey
        except ImportError as exc:
            raise ServiceError("approval.unavailable", "ML-DSA verification is unavailable.") from exc
        for raw_key in keys:
            try:
                VerificationKey(raw_key).verify(raw_signature, message, context=CONTEXT)
            except VerificationError:
                continue
            return
        raise ServiceError("approval.invalid", _INVALID)


def _ssh_armour(signature: str) -> bool:
    return "BEGIN SSH SIGNATURE" in signature.upper() or signature.lstrip().startswith("ssh-")


def verifier_from_environment(root: Path) -> ReviewerApproval:
    setting = os.environ.get("SCL_ALLOWED_SIGNERS", "").strip()
    if not setting:
        return ReviewerApproval()
    path = Path(setting).resolve()
    if path.is_relative_to(root.resolve()):
        raise ServiceError("approval.trust", "Allowed signers must be administered outside the agent checkout.")
    return ReviewerApproval(path)
