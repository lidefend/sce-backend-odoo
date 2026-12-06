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

## Hotfix lane

The generic candidate release is a full daily-release sequence and is too broad
for a frontend-only consumption fix. The governed
`daily.runtime.frontend.hotfix` entry now:

- rejects backend module, contract and configuration product changes;
- requires an exact governed source branch and full candidate/old SHA;
- synchronizes the exact candidate;
- builds and declares the affected frontend;
- regenerates the complete namespace entry, including practice;
- refreshes the declared duties without module upgrade;
- aligns every published duty to the candidate revision;
- verifies the complete public entry and build identity.

It deliberately omits product-version allocation, module upgrade and
published-face rebuilding. Mainline integration remains a later batch.

## Role-assignment create entry

The same user journey exposed a second action/menu form entry:

```text
企业初始化 → 企业角色分配 → 新建
```

Its `action_open` response declared the authoritative identity
`entry.smart_construction_core.menu_user_role_assignment` in
`sceneEnvelope.identity.key`, but the collection create action navigated to the
model form without carrying that identity. The model/create contract request was
therefore rejected with `SCENE_ADMISSION_REQUIRED`.

`ActionView` now consumes the loaded Contract V2 scene envelope as the action
surface identity and carries it as `scene_key` when opening a declared
`record_create` target. This is generic consumption of the existing declaration;
it does not infer a Scene from the model, menu, role or page title.

## Scene handling-entry action navigation

The Enterprise Initialization handling tiles exposed the same missing identity
at action navigation time. For example, 岗位管理 sent `action_open` without the
target Scene key and was rejected before its list contract could load.

The handling-entry resolver now carries the target Scene identity declared by
the selected menu node's `entry_target`, and scene navigation includes that
identity in the action route. No action, menu or environment object ID is
hardcoded.

Action navigation previously passed through the canonical Scene query
normalizer, which removed `scene_key` even when the target action required it
for admission. Action/menu routes now retain the declared Scene identity;
canonical Scene paths continue to strip redundant identity query keys.

Collection row navigation was a fourth independent consumer. Its record-open
target carried menu/action identities but omitted the owning Scene. The shared
row navigation runtime now carries the active Contract V2 Scene identity into
record entry, so row-open follows the same Scene rule as action and create
entry.
