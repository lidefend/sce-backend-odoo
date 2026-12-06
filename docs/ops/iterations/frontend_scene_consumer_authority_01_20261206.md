# Frontend Scene Consumer Authority 01

## Batch

- Layer: P0
- Module: `frontend/apps/web`
- Branch: `fix/frontend-scene-consumer-authority-20261206`
- Base: `b62a6cc15473ae092280cf18084b5f0d891cc05f`

## Objective

Consume the Scene identity already declared by backend facts through every
frontend navigation and Contract V2 request boundary. Remove independent Scene
resolution paths that cause the same declared target to behave differently
depending on whether it is entered from a scene tile, an action list, a row or a
record form.

## Boundaries

In scope:

- action/menu entry navigation;
- collection row opening;
- record create navigation;
- record action request identity;
- shared Contract V2 request identity;
- focused frontend tests for those boundaries.

Out of scope:

- backend contract schema or Scene derivation;
- Odoo ORM, ACL or business rules;
- validation-system redesign;
- direct database writes;
- mainline integration before topic acceptance.

## Current evidence

- A declared Scene menu target could be converted to `/a/:actionId`, losing the
  Scene identity required by `action_open`.
- Collection row navigation carried menu/action identities but not the owning
  Scene.
- Record create carried the Scene identity only after a component-specific fix.
- Record button requests can still be constructed without the same Scene
  identity.

## Completion criteria

- A single declared-Scene resolver is used by all frontend consumers.
- Scene targets use their canonical Scene route.
- Internal `/a` and `/f` transport carriers, where still required, preserve the
  same declared Scene identity.
- No product Scene is inferred from model, role, title or runtime database id.
- Focused tests are non-zero and passing.

## Inventory and convergence result

The topic found five independent consumer boundaries:

| Boundary | Previous behavior |
| --- | --- |
| Scene handling tile to action | dropped or stripped the declared target Scene |
| Action list row to record | carried menu/action but omitted Scene |
| Action list create to record form | constructed create route without the action contract Scene |
| Form record button | sent model/button identity without Scene |
| Form window/action navigation | constructed the next route without Scene |

The convergence rule now applied by the affected consumers is:

```text
declared Scene identity
→ canonical Scene route where the target is a Scene
→ same Scene identity in internal /a and /f transport
→ same Scene identity in Contract V2 and execute_button metadata
```

The implementation consumes existing declarations only. It introduces no
product action/menu/database id and does not infer a Scene from model, role or
menu title.

## Focused validation

- `verify.frontend.contract_header_action.unit`: passed, including Scene on
  window-action navigation.
- `verify.frontend.create_record_user_journey.unit`: passed, including Scene on
  `execute_button`.
- `verify.frontend.collection_row_action_identity.unit`: passed.
- `verify.frontend.scene_shell_contract.unit`: passed.
- `verify.frontend.record_form_return.unit`: 22 cases passed.
- `verify.frontend.lint.src`: passed.
- `verify.frontend.typecheck.strict`: passed.
- `make ci.local.iteration`: passed on the topic candidate; all required
  frontend/governance targets exited zero.

## Practice representative boundary

The topic candidate was deployed to Practice and the existing role-assignment
flow was re-run through the real UI.

Frontend result:

- opening the assignment row now carries the owning Scene identity;
- `execute_button` now includes
  `scene_key=entry.smart_construction_core.menu_user_role_assignment`;
- the earlier frontend `SCENE_ADMISSION_REQUIRED` failure is gone.

Backend result:

- the action request is rejected with
  `PERMISSION_DENIED / ACTION_CONTRACT_AUTHORITY_UNAVAILABLE`.

That response belongs to backend contract-action authority, not frontend Scene
consumption. It is a separate blocking topic and is not repaired by widening or
weakening this frontend topic.
