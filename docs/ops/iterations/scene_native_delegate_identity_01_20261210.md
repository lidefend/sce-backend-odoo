# Scene Native Delegate Identity 01

## Scope

P0 final navigation compilation only. This repair distinguishes a native
menu/action-derived Scene delegate identity from a designed Scene declaration.
It does not change tenant data, permissions, business Scene definitions, or the
frontend.

## Deployed Reproduction

- Source revision: `e3603490745d279f24799d32670344d012a093f8`
- Product version: `1.0.0-rc.92`
- Tenant: `demo`
- Identity: `wutao`, uid `41`, company `1`, role `business_config_admin`
- `login`: HTTP 200
- `system.init`: HTTP 500
- First failure:
  `ValueError: scene target lacks an explicitly designed scene contract:
  entry.smart_construction_core.menu_sc_my_work`
- Evidence:
  `.runtime/user-operation-validation/enterprise-initialization-rerun-20261210/report.json`

## Owner And Rule

`SceneShellCompiler` owns final native-entry Scene conversion. A final
navigation node may carry the exact stable key generated from its own native
menu/action identity. That key is accepted only when it equals the generated
native delegate key; any other undeclared Scene key remains fail-closed.

## Acceptance

- Exact generated delegate key resolves as `native_delegate`.
- A key generated from a different menu/action is rejected.
- An unknown designed Scene key is rejected.
- Affected unit suites pass with non-zero tests.
- After governed merge and deployment, `system.init` returns HTTP 200 and the
  existing configuration-administrator journey proceeds beyond startup.

## Local Verification

- `make verify.scene.shell_compiler.unit`: PASS, 23 tests.
- `make verify.navigation_contract_compiler.unit`: PASS, 9 tests.
- `make ci.local.iteration`: PASS; affected product-fact ORM gate reported one
  non-zero test and all selected targets exited zero.

Local evidence:

- `.runtime/scene-native-delegate-identity/scene-shell-compiler-r2.log`
- `.runtime/scene-native-delegate-identity/navigation-contract-compiler-r2.log`
- `.runtime/scene-native-delegate-identity/ci-local-iteration.log`

Remote PR integration and deployed user acceptance remain pending.
