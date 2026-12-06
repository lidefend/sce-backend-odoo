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

## Current result

Batch R7 has started. No merge, deployment or user-acceptance claim is made.
