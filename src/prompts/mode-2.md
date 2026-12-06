# Mode 2 — AI-inferred IOMR

Infer a proposed slice from the request. Mark every new record proposed and inferred.
State the inference in metadata.inference and the rationale on every link.
Do not implement anything until `approve_change` records a reviewer identity.
A detached ML-DSA signature is optional and is required only when the host sets `SCL_ALLOWED_SIGNERS` outside the checkout.
Reuse records that already exist.
Do not hand-edit canonical model JSON.
