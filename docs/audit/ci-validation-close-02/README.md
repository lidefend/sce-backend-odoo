# CI-VALIDATION-CLOSE-02 — Unified Evidence Identity and Safe Reuse

V3 only. Base: c80777db0d08505210ea04c22c88d48a1cd1711d (merged #1145).

Formal Product Layer: P4. Layer Target: existing evidence_scope and evidence authorities.
Module: validation tooling. Standard vs User-Specific: engineering standard.
Why Here: evidence identity/reuse is tooling responsibility. No product behavior changes.
Blast Radius: strict opt-in evidence API, offline tests, selection registrations and audit documents.
Excluded: V4/V5, executor cutover, database writes, product sources, required gate changes.

Status: V3 strict identity/reuse interface implemented; validation and independent review pending.

- [Evidence authority matrix](01_evidence_authority_matrix.md)
- [Identity and reuse contract](02_identity_and_reuse_contract.md)

The strict API is opt-in and uses the existing unit decision engine. It adds no evidence store or executor. Origin adapters remain mandatory and fail closed when absent. No legacy consumer is switched in this PR.

Exact-head delivery receipt: `.runtime/agent-runs/CI-VALIDATION-CLOSE-02-20261206/exact-head.json`. It is populated only after committing the candidate and rerunning affected checks; dirty development runs are not relabeled as candidate evidence.
