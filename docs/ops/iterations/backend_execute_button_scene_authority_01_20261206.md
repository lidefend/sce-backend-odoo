# Backend execute_button Scene Authority 01

## Batch

- Layer: P0
- Module: `smart_core`
- Branch: `fix/backend-contract-action-authority-20261206`
- Base: `73c72eeae25c728105e25d336eff03efd498f297`

## Objective

Preserve the request's declared Scene identity when `ExecuteButtonHandler`
reloads the current Contract V2 action authority.

## Root cause

The frontend sends `scene_key` in the `execute_button` request meta. The handler
reads `action_id` and `menu_id` from that meta, but its internal
`ui.contract.v2` reload omits `scene_key`. The second contract load therefore
loses the Scene that admitted the original request and fails with
`ACTION_CONTRACT_AUTHORITY_UNAVAILABLE`.

## Boundaries

In scope:

- `execute_button` fresh contract authority request;
- focused smart_core tests;
- representative Practice role-assignment activation after PR integration.

Out of scope:

- frontend Scene routing;
- Odoo ORM, ACL or transaction mechanisms;
- business-role model changes;
- direct database writes.

## Completion criteria

- Request meta `scene_key` is forwarded to the fresh Contract V2 load.
- The assembled contract cache input digest and cache version are re-pinned for
  the changed assembly input.
- The backend focused planner maps `execute_button.py` to the existing
  `TestBusinessRole` independent audit, which exercises role-assignment action
  execution through the same handler.
- Existing action/button, status and route-authority checks remain intact.
- Focused smart_core tests are non-zero and passing.
- Representative Practice activation no longer fails with
  `ACTION_CONTRACT_AUTHORITY_UNAVAILABLE`.

## Focused validation

- `verify.execute_button.authority.unit`: 45 tests passed.
- `verify.business_role.orm`: 65 tests passed, including the four
  Scene-aware action/contract fixtures.
- `make ci.local.iteration`: passed after re-pinning the assembled-cache input
  digest and cache version; the affected ORM lane executed 72 tests.
- `test.candidate.contract-profiles.orm`: 0 failed, 0 errors of 11 tests after
  its Contract V2 fixtures declared their native entry Scene identities.
- `verify.node_component_capabilities.unit`: 17 tests passed after the
  route-level fixtures stopped bypassing the current Scene envelope.
- Frontend delivery-hardening targets now carry the released native menu
  `scene_key`, so direct list/record routes exercise the same declared Scene
  identity as navigation.
- Native navigation query carry preserves `scene_key`, so list → form → return
  does not lose the Scene identity that admitted the entry.
- Local `backend_suite_plan.py --focused`: passed after mapping
  `execute_button.py` to the existing `TestBusinessRole` independent audit.
