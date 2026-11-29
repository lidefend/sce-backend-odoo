# P1 native view custom-frontend closure

## Candidate

- Branch: `feature/p1-native-view-frontend-main-afd7720d`
- Baseline: `afd7720d11509cd2184c5f7a54d5099202ba8272`
- Stage identity: HEAD plus explicit dirty scope; not a frozen release candidate.
- Repository: `/home/lidefend/workspace/sce-backend-odoo-agent-worker`
- Isolation: the original branch at
  `70da65e93ce376abaa8ac8a8c3ee28fffceb76f4` is retained as the recovery
  point. The pre-main-sync candidate at
  `46d4b8948416fba3df2139f0f1d0365d4a21832f` is also retained. This candidate
  carries only the P1 view closure and its generic P0
  hierarchy/QWeb parser dependency, without PR #1060 or platform-management
  page work.

## Scope

The installed P1 formal product menu source declares these action modes:

`tree/list`, `form`, `kanban`, `pivot`, `graph`, and `activity`.

`search` is an auxiliary view consumed with each collection. `hierarchy` is
also used as a P1 tree presentation through the native
`smart_hierarchy_browser`/`smart_hierarchy_planner` classes. A native
`calendar` profile is published by an installed Odoo task action even though
the current formal P1 menu source has no calendar-mode action.

QWeb authentication, branding and report templates are not navigable business
pages. Gantt and dashboard remain explicit readable fallbacks because the
installed formal P1 menu source declares neither as a page mode.

## Consumer matrix

| Native surface | Existing custom-frontend consumer |
| --- | --- |
| tree/list | `ListPage` and collection runtime |
| form | canonical native form runtime |
| kanban | `KanbanPage` |
| search | `ActionSurfaceToolbar` and `searchContract` |
| pivot/graph | governed profile resolver and `AnalysisPage` |
| calendar | governed profile resolver and `CalendarPage` |
| activity | governed profile resolver and `ActivityPage` |
| native hierarchy / P1 hierarchy tree | existing `HierarchyBrowser` |

## Defects closed

1. `app.view.config` treated a valid hierarchy parser result as unknown,
   discarded the `hierarchy` block, and emitted a reduced form fallback.
2. The V2 assembler assumed one wrapped parser shape. It now accepts direct or
   wrapped native payloads and normalizes calendar
   `date_slots`/`color_slots`/`native_attrs`.
3. `properties` fields are published as `readable_value` display facts instead
   of failing generic semantic projection.
4. Calendar moved from `core.readable_records` to the dedicated
   `core.calendar` renderer.
5. Calendar event controls use `ScButton` with a registered
   `calendar-event` appearance instead of bypassing the primitive adapter.
6. V2 schema, decoder, normalized store, render-authority matrix, cache
   version and test coverage registry were synchronized.
7. The isolated branch exposed a missing P0 dependency: `hierarchy` was parsed
   as an unknown view type and QWeb had no structural projection. The generic
   hierarchy/QWeb parser mixin, contract whitelist, surface declaration, guard
   and focused tests are restored without reintroducing the newer mainline's
   removed `header_buttons` behavior.
8. The first isolated ORM run also found the P1 test calling the retired private
   `_dispatch_native_surface_source` helper. The test now uses the public
   `UiContractV2Handler.handle()` chain and reads the final
   `calendarProfile`, `hierarchyProfile` and `collection_presentation`.
9. The style guard rejected page-owned global calendar tone variables. The tone
   mapping now lives in the existing TDesign token bridge, leaving
   `CalendarPage.vue` as a consumer only.

## Verification

- `make ci.local.iteration`: PASS on the replayed candidate against
  `afd7720d`; 58 required targets executed, 1401 tests executed, and no
  unmapped paths.
- Receipt:
  `.runtime/frontend-dev-validation/executions/20261129T221201Z-1325653-599032145/receipt.json`
- `make verify.native_view.frontend_closure.orm`: PASS; 4 real ORM tests on a
  worktree-scoped disposable P1 database.
- `make verify.native_advisory.unit`: PASS; 73 parser and advisory tests.
- `make verify.view.orchestration_boundary_guard`: PASS.
- `make verify.frontend.collection_view_semantics.unit`: PASS; 85 Python tests
  plus the collection semantic runtime checks.
- `make verify.frontend.view_type_render_coverage.guard`: PASS.
- `make verify.unified_page_contract.v2.assembler`: PASS; 9 tests plus the
  assembler guard.
- `make verify.unified_page_contract.v2.schema`: PASS; schema SHA-256
  `e73eee393473cfb8874a9e6d40786d9381082b403f4510d6044247482397ef76`.
- Strict typecheck, style, primitive-adapter and collection semantic guards:
  PASS.

The persistent `local.dev` container currently mounts the primary worktree's
backend source, so it was not used as evidence for this branch's backend code.
Current backend behavior was exercised through the worktree-scoped disposable
`local.test` profile.

## Status boundaries

- Local target validation: passed on the dirty isolation candidate.
- Clean exact-HEAD revalidation: passed on
  `7ac250b9e43762b42060acc9a4e4bcd2950244e8`.
- Remote PR integration: not run.
- Mainline integration: not run.
- Deployment: not run.
- Target-user browser acceptance: not run.
