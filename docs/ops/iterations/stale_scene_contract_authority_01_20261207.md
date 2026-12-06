# Stale Scene Contract Authority

## Identity

- Branch: `fix/stale-scene-contract-source-20261207`
- Baseline: `cf68b6bd0c9170ad0646adbbd2364ec2dbc9135f`
- Goal: `STALE-SCENE-CONTRACT-AUTHORITY-01-20261207`

## Finding

The practice tenant still received `projects.intake` in `system.init` even though:

- the installed database has no active or published `projects.intake` scene;
- the imported scene parameter is empty;
- the current scene registry excludes `projects.intake`;
- the project initiation entry is a native menu/action/view page.

The stale source was the exported `docs/contract/exports/scenes/stable/LATEST.json`,
which still contains `projects.intake` with a `TARGET_MISSING` route. The scene
runtime currently loads that export before current scene declarations.

## Responsibility

The defect belongs to P0 scene runtime source precedence. The frontend correctly
fails closed when the delivered target cannot be rendered.

## Planned Checks

| Check | Layer | Status |
| --- | --- | --- |
| Stale contract-only scene excluded when current declarations exist | L2 | passed |
| Explicit pinned rollback still uses exported contract | L2 | passed |
| `make verify.scene.company_route_scope_cache.orm` | L2 ORM | passed, 17 tests |
| `make ci.local.iteration` | affected local iteration | passed, 15 targets |
| Backend focused planner exact-input replay | remote integration | passed after audit mapping |
| Practice `system.init` no longer contains `projects.intake` | L3 runtime readback | pending |

## Verification Evidence

- Receipt: `.runtime/test-baseline/1796594553240351019/receipt.json`
- Original log: `.runtime/test-baseline/1796594553240351019/odoo.log`
- Result: `ORM_RESULT_GUARD=PASS tests=17`
- Local iteration receipt:
  `.runtime/frontend-dev-validation/executions/20261206T220443Z-1341650-136599708/receipt.json`
- `scripts/ci/test_backend_suite_plan.py`: 92 tests passed.
- Focused planner replay maps `scene_runtime_orchestrator.py` to
  `TestCompanyRouteScopeCache` and `verify.scene.company_route_scope_cache.orm`.

## Next Exact Step

Commit the planner mapping, publish the new exact HEAD, merge after required CI,
and after deployment verify that practice `system.init` no longer contains
`projects.intake`.
