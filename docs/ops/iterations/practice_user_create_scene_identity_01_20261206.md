# Practice User Create Scene Identity Hotfix 01

Status: active
Layer: P0 frontend Contract V2 consumption

## Product failure

The practice configuration administrator opened:

`企业初始化 → 用户设置 → 新建`

The page reached `/f/res.users/new` but rendered `加载失败`.

The real intent sequence showed:

1. `action_open` carried `scene_key=enterprise.user`.
2. The subsequent `model/create` request kept `action_id` and `menu_id`
   but dropped `scene_key`.
3. `ui.contract.v2` correctly rejected the request with
   `SCENE_ADMISSION_REQUIRED`.

Project creation works because it starts from a Scene route. The user-create
failure starts from a native action/menu list and loses the declared Scene when
the frontend redirects into the record form.

## Fix boundary

The frontend record-form loader now:

- prefers an explicit route Scene identity;
- otherwise reads the Scene identity already published on the current native
  action/menu metadata;
- sends that identity in the Contract V2 `model/create` request.

No backend Scene formula, contract schema, ACL, ORM or business rule is changed.

## Acceptance

- `record_form_return_navigation_test`: 22/22 PASS.
- `make ci.local.iteration`: PASS; five remaining affected targets executed
  after reuse.
- Scene entry contract: 110 cases PASS.
- Frontend lint, strict typecheck and systemic static guards PASS.

## Runtime acceptance remaining

- Practice UI: create a user through the real administrator form.
- Login as the new user and verify allowed company, active role, token refresh
  and `system.init` role surface.
- Deploy as an exact candidate hotfix before mainline integration.
