# Scene Navigation Projection

## Objective

Keep the Scene layer as composition and projection over the published product
surface and native authorization facts. Tenant scene-enablement records must not
become a second authority that removes an otherwise released, natively visible
and ACL-authorized entry.

## Runtime finding

On `sc_demo` at `e87c8ff6e4586da8fab25c1ace334753f83fe7a7`, `demo_role_pm`
had the project role and capability groups, the project menus and Actions were
natively authorized, and the active release snapshot contained all 142 released
pages including project ledger and initiation. Direct `DeliveryEngine` output
contained 80 leaves, but `system.init` returned only 6 because the Scene
navigation hook removed every business placement when no tenant
`sc.scene.company.enablement` or `sc.scene.tenant.enablement.*` fact existed.

That is a second authorization fact in the wrong layer.

## Batch boundary

- P1 `smart_construction_scene` composition hook only.
- Focused Odoo regression test and the existing Scene responsibility document.
- No frontend, contract schema, native menu/Action, ACL/record-rule, release
  snapshot, persistent database or deployment change.

## Validation

- `make verify.scene.company_route_scope_cache.orm`: passed, 17 tests.
- `make ci.local.iteration`: passed, five executed affected targets plus one
  unchanged focused-group reuse; the owning-module baseline is deferred to
  exact-head remote integration.
- Syntax compilation and `git diff --check`: passed.

The new regression proves that a published project ledger and project-initiation
entry remain in the effective route authority without any tenant scene-enablement
row. Writing explicit tenant disable rows afterwards does not change that result,
so scene data is no longer a second navigation authority.

## Limits

This batch does not deploy or claim user acceptance. The complete
`smart_construction_scene` module baseline remains remote integration work, and
the daily runtime still serves the previous revision until deployment.
