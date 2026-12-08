# CONTRACT-GOVERNANCE-01 first-batch audit

## Identity and boundary

- Repository: `sce-backend-odoo`
- Baseline: `e846303c95755fafa90fd0dea13f698bf3fdb8c1` (`origin/main` at audit start)
- Branch: `audit/CONTRACT-GOVERNANCE-01-20261208`
- Worktree: `/home/lidefend/workspace/sce-backend-odoo-contract-governance-01`
- Formal product layer: P0 contract governance
- Scope: CG-01 through CG-06, read-only audit deliverables

## Exclusions

- Product source, schema, frontend, runtime configuration and database changes
- CG-07 through CG-13
- PR creation, deployment and user acceptance
- Historical system.init payload substitution

## Evidence sources

1. Current `origin/main` source tree at the exact baseline SHA.
2. Matching user-provided system.init payload, when its exact artifact path is available.
3. Existing schemas, decoders, guards and tests in the same source tree.

## Current state

Audit context registered. Trace and matrix production pending.
