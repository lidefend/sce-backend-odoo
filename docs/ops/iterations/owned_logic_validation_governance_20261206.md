# Owned Logic Validation Governance (2026-12-06)

Status: active
Layer: P4 validation and release tooling

## Objective

Make Owned Logic the minimum repository validation obligation and preserve
changed-impact and explicit-risk obligations. This branch is independent from
the Scene / Contract V2 product delivery in PR #1144.

## Required responsibility

`required = owned baseline union changed impact union explicit risk`

Owned Logic may remove repeated proof of generic Odoo installation, ORM, menu,
action, view and ACL mechanics. It may not remove validation of a changed
business model, ACL, workflow, configuration fact, frontend surface or public
contract.

## Lanes

- Ordinary PR: owned baseline plus affected business/frontend/tooling checks.
- `ci:candidate`: ordinary PR responsibility plus the selected candidate
  qualification lanes.
- Scheduled release: release qualification on exact current main, with its
  declared additional release evidence.
- Operator full audit: explicit owner-dispatched full audit, distinct from the
  scheduled result.

## Integrity requirements

- Every baseline target must resolve to a registered recipe and executable
  non-zero assertion.
- Unknown changed paths and incomplete ownership mappings fail closed.
- Excluded legacy checks require explicit replacement coverage.
- CI local.test credentials use a private exact-identity profile without
  bypassing the existing credential guard.
- Cleanup supports `full`, `standard`, `owned_logic` and `skip`.

## Current R2 result

The owner has frozen `docs/architecture/product_validation_responsibility_v1.md`
as the unique validation responsibility architecture.

The P4 governance work is isolated in PR #1148. PR #1144 remains a product-only
Scene / Contract V2 candidate and is not used to validate this governance
change.

Implemented in R2:

- Configuration facts execute a scoped installed-fact/contract projection.
- Changed field declarations execute an installed descriptor projection; dynamic
  semantics without a mapping block.
- The field projection probe reuses the existing P0 descriptor-conformance test
  carrier; no new test package entry or product module baseline is introduced.
- Unknown/invalid/nonexistent product paths block before producer plans run.
- Responsibility categories are cross-checked with path ownership, selector
  entrypoints and executable assertion targets.
- Owned-logic cleanup is bound to the exact worktree local.test project.
- Candidate/Release run the reviewed business-completion contract covering
  contract approval, payment approval/rejection, readback and cross-company
  isolation.
- Release evidence requires the exact business-completion receipt, case set,
  tree and artifact hashes.
- Auxiliary demo/acceptance suites are manual diagnostics, not scheduled release
  evidence.

Passed local focused checks:

- owned-logic validation and responsibility execution;
- Release business-completion contract/unit;
- CI risk, path ownership, backend impact and Workflow contracts;
- scheduled gates and main full-release evidence;
- frontend incremental selector suite;
- local test/changed-test unit suite.

Local P4 scope is explicit. Product P0/P1 contract and ORM targets selected by
broad path mappings are excluded in the active run because this candidate
changes no product code, configuration, contract or runtime behavior. The
exact installed-field projection and Release L3 samples are executed separately
and bound to their own evidence.

The real Release business-completion target collected and passed four exact
tests in the isolated local.test database. That dirty-worktree attempt is
diagnostic only; the clean committed HEAD must produce the final receipt.

No merge, deployment or user-acceptance claim is made by this run record.
