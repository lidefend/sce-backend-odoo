# SYSTEM-INIT-SCHEMA-01

## Scope

Current main: `6c38c5680e12b40d22779d0c878402405bd80357`.

This P0 batch establishes one formal SystemInit V2 schema, mode-specific
required/optional/forbidden fields, TypeScript parity, backend response
validation and frontend bootstrap decoding.

## Layer and boundaries

- Formal Product Layer: P0 platform kernel.
- Layer Target: `smart_core` SystemInit protocol and generic frontend startup consumption.
- Standard vs User-Specific: platform-generic protocol governance.
- Why Here: P0 owns response assembly, schema and runtime contract consumption.
- Why Not Elsewhere: P1/P2/P3 supply business facts; they do not define startup protocol structure.
- Blast Radius: startup envelope assembly, TypeScript schema, session bootstrap and their focused guards.

## Exclusions

- No field deletion or payload-size optimization.
- No navigation, Scene or business authorization redesign.
- No database cache or incremental delivery implementation.
- No deployment or release snapshot refresh.

## Result

Implemented one canonical Draft 2020-12 SystemInit V2 schema in
`contracts/schemas/system-init.yaml`.

The schema now:

- rejects undeclared top-level fields;
- declares the common boot/preload/debug user envelope;
- distinguishes user and HUD contract modes;
- requires debug `startup_inspect.scene_governance` at the actual transport path;
- rejects legacy top-level `preload`, `scene_governance`, `scene_version` and
  intent-catalog carriers;
- keeps product-extension fields such as `ext_facts`, `dictionary_data_meta`
  and `navigation.scenario_surface` optional when the installed product does
  not produce them.

The root schema is compiled into two machine artifacts:

- `frontend/packages/schema/src/systemInitContract.generated.ts`
- `addons/smart_core/core/system_init_contract_schema_generated.py`

This preserves one source of truth while making the schema available inside the
Odoo container, which does not mount the repository-level `contracts/`
directory.

## Runtime behavior

- `SystemInitHandler` validates the final data envelope against schema and
  selected contract/build modes before returning success.
- The web bootstrap validates the complete response before applying user,
  navigation, Route Authority, Scenario Surface, workspace and diagnostic
  state.
- `version.scene_version` is now consumed from its declared location.
- Debug `startup_inspect.scene_governance` is connected to the existing
  `session.sceneGovernance` state.
- Top-level `preload` is retired from the client contract; preload remains an
  internal build mode and client demand continues through `workspace_home`.

## Validation

- `verify.system_init.contract.schema.guard`: passed, 8 backend tests,
  2 guard tests and 7 registry tests.
- `verify.frontend.system_init.contract.unit`: passed, 8 decoder tests.
- `verify.frontend.typecheck.strict`: passed.
- Odoo HTTP `TestIntentSmoke.test_system_init_intent`: passed on minimal
  `smart_core` installation.
- Odoo HTTP preload, debug and HUD contract tests: passed.
- `verify.backend.navigation_delivery.unit`: passed.
- `verify.frontend.navigation_shell.unit`: passed.
- `verify.frontend.lint.src`: passed.
- `verify.frontend.dev.incremental.unit`: passed, 378 tests.
- `verify.smart_core.intent_smoke.orm`: passed, 13 tests.
- `verify.ci.workflow.contract`: passed.
- focused `backend_suite_plan` replay: passed with the new independent audit
  runtime mapping and no unresolved shared runtime inputs.
- `verify.frontend.workspace_scenario_lifecycle.unit`: passed.
- `ci.local.iteration`: passed on the final affected target set.
- `ci.delivery.freeze.prepare`: passed.

## Remote validation routing correction

The first exact-head PR run exposed a validation-routing defect rather than a
SystemInit product failure. `test_intent_smoke.py` was routed both to the real
backend module suite and to hosted-runner `TOOL_CHECKS` through
`verify.smart_core.intent_smoke.orm`. The latter invokes `local.test`, which
requires a registered local credential file that does not exist on the hosted
runner.

The ORM target is now owned by `backend_suite`; the backend impact tool checks
retain only offline schema and frontend decoder tests. A focused planner
regression test prevents the host-only ORM target from returning to
`TOOL_CHECKS`.
