# BACKEND-EXECUTION-CHAIN-GOVERNANCE-20261202

## Scope

- Formal Product Layer: P0 platform kernel, with P1 consumer cleanup and P4
  audit tooling.
- Layer Target: backend intent transport, dispatch, handler registry, native
  operation execution and direct HTTP execution surfaces.
- Module: `smart_core`, `smart_construction_core`.
- Standard vs User-Specific: platform standard.
- Baseline: `363154ec7f4dfcfbefa8744e08ea5f2230433981`.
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
| `verify.docs.links` | passed, 5 tests | `.runtime/agent-runs/BACKEND-EXECUTION-CHAIN-GOVERNANCE-20261202/docs-links.log` |
| `verify.agent.ledger.unit` | passed, 18 tests | `.runtime/agent-runs/BACKEND-EXECUTION-CHAIN-GOVERNANCE-20261202/agent-ledger-rerun.log` |
| `verify.intent.execution_boundary.guard` | passed, 35 tests | `.runtime/agent-runs/BACKEND-EXECUTION-CHAIN-GOVERNANCE-20261202/intent-boundary.log` |

All three checks are registered in the active run and currently resolve as
reusable for the same HEAD and declared inputs. These are local governance
receipts, not PR integration or release evidence.

## Status

- Phase 0 static inventory: complete.
- Runtime registry reconciliation: not run.
- Product code changes: not started.
- PR: not created.
- Deployment: not run.
- User acceptance: not run.

## Next Exact Step

Confirm the four decisions in section 7 of
`docs/architecture/backend_execution_chain_convergence_v1.md`; then implement the
machine-readable execution-family inventory and fail-closed registry guard before
migrating routes or handlers.
