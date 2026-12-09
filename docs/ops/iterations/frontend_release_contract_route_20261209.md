# Frontend Release Contract Route 01

## Batch boundary

- Goal: `FRONTEND-RELEASE-CONTRACT-ROUTE-01`
- Branch: `fix/frontend-release-contract-route-20261209`
- Baseline: `399481f33883cc66363237b574008b7686515970`
- Formal Product Layer: P4
- Layer Target: frontend release verification consumer
- Module: frontend release verification

## Release-gate finding

The explicit complete release gate on main `399481f33883` successfully ran the
isolated acceptance fixture, backend, production frontend build and navigation
startup. The delivery-hardening browser then opened:

`/r/payment.request/39?...`

The current product router intentionally exposes `/p/:sceneKey` and does not
register `/r/:model/:id` or `/s/:sceneKey`. The browser therefore reached
`not-found` before issuing Contract V2. This is a release-verifier defect, not a
missing payment record: the ORM fixture had already created the record and its
native record-open contract test exists.

## Repair

- Release-probe record routes use `/p/:sceneKey?record_id=...`.
- Release-probe collection routes use `/p/:sceneKey`.
- Contract response matching consumes `source_type=scene_contract`, `scene_key`
  and `record_id` rather than retired action/form route operations.
- Guards fail if the release probe reintroduces `/r/` or `/s/` product routes.
- No product route, business permission, fixture record or performance budget is
  changed by this batch.

## Verification

- `make verify.frontend.delivery_hardening.guard`: passed 63 tests and the
  delivery-hardening architecture guard.
- `make verify.frontend.contract_route.guard`: passed.
- `make ci.local.iteration`: passed all 23 affected local targets.
- The recurrence is recorded as `PIT-129`.
- A forced exact-head full frontend release lane and the new exact-main complete
  release gate remain required runtime integration evidence.

## Rollback

Revert the release-verifier route generation and matching assertions. Product
code and persistent business data are unchanged.
