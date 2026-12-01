# BACKEND-EXECUTION-CHAIN-GOVERNANCE-20261202

## Scope

- Formal Product Layer: P0 platform kernel, with P1 consumer cleanup and P4
  audit tooling.
- Layer Target: backend intent transport, dispatch, handler registry, native
  operation execution and direct HTTP execution surfaces.
- Module: `smart_core`, `smart_construction_core`.
- Standard vs User-Specific: platform standard.
- Original baseline: `363154ec7f4dfcfbefa8744e08ea5f2230433981`.
- Current replay base: `bb4cbf9d07681c96fe08aa36efc865cdfe742e2a`.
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

Execution-family declarations, transport classification and mutation-safe
`su_env` enforcement remain pending. No database migration, deployment or user
acceptance was performed.

## Status

- Phase 0 static inventory: complete.
- Runtime registry reconciliation: not run.
- Product code changes: Phase 1 fail-closed identity registry implemented.
- PR: not created.
- Deployment: not run.
- User acceptance: not run.

## Next Exact Step

Add the machine-readable execution-family declaration contract and transport
registry against the now fail-closed intent and alias catalog. Transport
migration and `su_env` restriction follow the command taxonomy in section 7 of
`docs/architecture/backend_execution_chain_convergence_v1.md`.
