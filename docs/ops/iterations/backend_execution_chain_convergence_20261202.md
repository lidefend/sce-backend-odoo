# BACKEND-EXECUTION-CHAIN-GOVERNANCE-20261202

## Scope

- Formal Product Layer: P0 platform kernel, with P1 consumer cleanup and P4
  audit tooling.
- Layer Target: backend intent transport, dispatch, handler registry, native
  operation execution and direct HTTP execution surfaces.
- Module: `smart_core`, `smart_construction_core`.
- Standard vs User-Specific: platform standard.
- Original baseline: `363154ec7f4dfcfbefa8744e08ea5f2230433981`.
- Current replay base: `a13d670bf1d977a3c4e6c6ae11c54b99f3abc2cd`.
- Branch: `refactor/backend-execution-chain-governance-20261202`.

## Phase 0 Result

This phase establishes the static baseline only. It does not modify product
behavior.

Current repository facts:

- 51 controller routes across the two backend modules;
- 40 routes declared with `auth=public` and 11 with `auth=user`;
- 172 static handler intent declarations (`smart_core`: 122,
  `smart_construction_core`: 50);
- 27 handler files containing 112 direct `create`/`write`/`unlink` calls;
- three duplicate static intent declarations: `app.catalog`, `app.nav`,
  `app.open`.

These counts are static inventory, not proof that every declaration is active
in the runtime registry. Runtime reconciliation must account for computed intent
constants and database-configured extension loading.

## Initial Findings

1. `/api/v1/intent` already has centralized identity, intent permission,
   handler group authorization, transaction and response handling.
2. Direct HTTP controllers still expose business-like surfaces for execute
   button, menus, metadata, preferences, portal dashboards and capability
   matrices.
3. Generic mutation intents are closed and use `NativeOperationProxy`; the
   remaining problem is not generic CRUD.
4. Most direct ORM mutations are configuration, collaboration or domain
   commands. They require explicit ownership classification, not a blanket
   replacement.
5. The construction module declares unused duplicate app-shell handler classes;
   its active contribution map does not register them.
6. Exact duplicate registrations currently warn and overwrite inside the base
   registry. Cross-module extension-loader conflicts fail closed, but the base
   registry and alias path are not equally strict.
7. `BaseIntentHandler` exposes `su_env` to every handler. It remains legitimate
   for selected read-only metadata/projection work but is not safe as an
   implicit mutation authority.

## Decision Boundary

The target model separates:

- projection reads;
- native CRUD;
- native business commands;
- configuration lifecycle commands;
- collaboration commands;
- file transport;
- authentication;
- platform operations.

The owner must confirm the exception and command categories before source
changes. See `docs/architecture/backend_execution_chain_convergence_v1.md`.

## Static Evidence Commands

```text
AST scan of handler INTENT_TYPE declarations
AST scan of controller @http.route declarations
AST scan of handler create/write/unlink call sites
AST duplicate-intent scan across smart_core and smart_construction_core
source review of intent_dispatcher, intent_router, BaseIntentHandler,
intent_authorization, intent_permission, NativeOperationProxy,
extension_loader and handler_registry
```

## Local Check Receipts

| Check | Result | Evidence |
| --- | --- | --- |
| `verify.docs.links` | passed, 5 tests | `.runtime/agent-runs/BACKEND-EXECUTION-CHAIN-GOVERNANCE-20261202/docs-links-phase1.log` |
| `verify.agent.ledger.unit` | passed, 18 tests | `.runtime/agent-runs/BACKEND-EXECUTION-CHAIN-GOVERNANCE-20261202/agent-ledger-phase1.log` |
| `verify.intent.execution_boundary.guard` | passed, 58 tests | `.runtime/agent-runs/BACKEND-EXECUTION-CHAIN-GOVERNANCE-20261202/intent-boundary-phase1.log` |

All three checks are registered in the active run and currently resolve as
reusable for the same HEAD and declared inputs. These are local governance
receipts, not PR integration or release evidence.

## Phase 1 Progress

The first identity-registry convergence is implemented:

- platform handler auto-registration no longer warns and overwrites on duplicate
  canonical intents or aliases;
- canonical and alias ownership is preflighted as one declaration and published
  atomically, so a failed alias collision leaves no partial handler entry;
- extension loading rejects undeclared names and normalizes declared aliases
  through the same ownership rule;
- empty, malformed and duplicate aliases fail closed.

The affected `verify.intent.execution_boundary.guard` entry passed with 58 tests
across the generic native operation boundaries, registry conflict cases,
extension lifecycle cases and the existing execution-boundary guard.

The owning-module runtime lane then loaded the real `smart_core` registry through
the isolated `local.test` profile:

```text
make local.test.test MODULE=smart_core TEST_TAGS=extension_runtime_context
```

The disposable attempt database
`sc_test_8a2ebaf70936_f0ba63f48410` passed 6 tests with `source_unchanged=true`.
The original log is
`.runtime/test-baseline/1796154750605668019/odoo.log`; its machine receipt is
`.runtime/test-baseline/1796154750605668019/receipt.json`. This verifies that the
real handler catalog still builds and is isolated by Odoo Registry.

`verify.changed_tests.orm` was not used as the result owner because it correctly
rejected the mixed production-plus-test change as outside its test-only lane.
The owning-module `local.test` result above is the runtime evidence instead.

The default incremental entry then passed with no unmapped paths:

```text
make ci.local.iteration
```

It executed six targets and reported 147 tests: 101 permission-truth ORM cases,
2 extension-lifecycle ORM cases, 6 extension-runtime ORM cases, 17 extension
runtime unit cases and 21 test-coverage registry cases. It also reused the 58
execution-boundary tests, 315 planner cases and 18 agent-ledger cases unchanged.
The machine receipt is
`.runtime/frontend-dev-validation/executions/20261201T195718Z-221457-825559015/receipt.json`.

The next increment adds the machine-readable execution-family contract. The
affected offline boundary entry now passes 68 tests, including decisions for
generic native operations, configuration lifecycle, authentication,
collaboration, file transport, platform operations, model-owned commands,
projection reads and invalid explicit declarations.

The real Odoo catalog test imports every repository handler package, resolves at
least 100 concrete handler classes and asserts that all eight execution families
are represented. It passed 7 tests through the disposable `local.test` profile:

```text
make verify.extension.runtime_context.orm
```

The original log is
`.runtime/agent-runs/BACKEND-EXECUTION-CHAIN-GOVERNANCE-20261202/execution-family-extension-runtime-orm-final.log`.

The first full incremental run for this increment stopped in
`verify.daily.permission_truth.capability.orm`: the server logged HTTP 200 for
`system.init`, while the client raised `requests`/`urllib3` `TimeoutError` in
`TestIntentSmoke.test_system_init_intent`. There was no permission, registry or
contract assertion failure. The exact failing test then passed in isolation:

```text
make local.test.test MODULE=smart_core \
  TEST_TAGS=/smart_core:TestIntentSmoke.test_system_init_intent \
  LOCAL_TEST_TEMPLATE_MODULE=smart_construction_bundle
```

This failure is classified as `environment_defect` under concurrent long-chain
CI load. It is not converted into a full-target PASS.

The transport registry is now declared on every controller and checked by the
same boundary entry. All 46 routes currently resolve as:

- one `business_intent` route;
- 10 `authentication` routes;
- 20 `platform_control` routes;
- three `public_product_catalog` routes;
- one `runtime_reference` route;
- 11 frozen `business_compatibility` routes.

The compatibility routes are an explicit only-shrink
baseline. Adding another one fails the guard. Authentication, platform control,
catalog and runtime-reference remain explicit non-business-intent transports.
The boundary entry now passes 74 tests with zero route-classification errors.

Five direct routes were retired first because their unique intent successors
already exist and no current product consumer remains:

- `/api/execute_button` -> intent `execute_button`;
- `/api/menu/tree` and `/api/user_menus` -> `app.init` / `system.init`;
- `/api/meta/describe_model` -> intent `meta.describe_model`;
- `/api/ui/contract`, which already returned a permanent 410 response.

The controller transport guard now reports 46 routes, 11 compatibility routes
and zero errors. The frontend API smoke entry follows login with
`/api/v1/intent` and `app.init`, so it verifies the supported business entry
instead of the retired menu route.

Mutation authority is now closed at the base handler. The `su_env` property
raises for every mutation-capable execution family; projection families retain
their existing metadata access. The mutation-only `metadata_env` exception
requires an explicit read-only declaration and the current `execute_button`
implementation uses it only to load the action contract and route authority.
Final button execution remains on the actor `env`.

Validation for this increment:

- `verify.intent_group.authorization.unit`: 61 tests passed, including denial of
  `su_env` reads and writes for mutation handlers and the declared read-only
  metadata exception;
- `verify.execute_button.authority.unit`: 43 tests passed;
- `verify.native_business.execution.orm`: 7 real ORM cases passed after the
  lazy signature mapping was corrected.

Retiring the remaining 11 compatibility routes remains pending. No database
migration, deployment or user acceptance was performed.

## Mainline Impact Repair

The first exact-head backend impact run exposed five mainline-facing failures.
Four were test-client declaration drift: the shipped renderer advertises
`view.form.v1`, while the affected form-contract tests supplied only node
capabilities and were therefore correctly denied by the Action View renderer
gate. The tests now declare the same renderer capability as the production web
client. The remaining failure was a P1 default-data defect: three business-role
capability keys had four segments and violated the repository's three-segment
capability naming convention. The keys are now
`business.role_version.manage`, `business.role_assignment.manage` and
`business.role_audit.read`.

The affected class set passed 136 tests in a disposable `local.test` database:
`TestCapabilityLintGate`, `TestBusinessRole`,
`TestCoreExtensionV2Finalize`, `TestCompanyProjectRefundFeedback` and
`TestContextWorkspaceNativeLowcode`.

## Status

- Phase 0 static inventory: complete.
- Runtime registry reconciliation: not run.
- Product code changes: Phase 1 fail-closed identity registry,
  execution-family contract, controller transport registry and mutation-safe
  superuser boundary implemented.
- PR: not created.
- Deployment: not run.
- User acceptance: not run.

## Next Exact Step

Retire or delegate the remaining 11 frozen direct-business compatibility routes while
preserving the actor-only mutation environment and native permission chain.
