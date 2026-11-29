# P1 native view custom-frontend closure

## Candidate

- Branch: `feature/p1-native-view-frontend-main-5e6e7d27`
- Baseline: `5e6e7d2737b8734df2c74cc2f1d7569cc5713a31`
- Stage identity: HEAD plus explicit dirty scope; not a frozen release candidate.
- Repository: `/home/lidefend/workspace/sce-backend-odoo-agent-worker`
- Isolation: the original branch at
  `70da65e93ce376abaa8ac8a8c3ee28fffceb76f4` is retained as the recovery
  point. The pre-main-sync candidate at
  `46d4b8948416fba3df2139f0f1d0365d4a21832f` is also retained. This candidate
  was followed by the review-remediation recovery point at
  `fefac89603a949b8d71b12fc09baabd76de6f2ab`. The current candidate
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
10. Independent review found that Odoo calendar views declare their canonical
    scale through `mode`, while the contract only read `default_scale`; the
    frontend then silently defaulted missing values to month. The parser and
    assembler now normalize `mode`, and unsupported scales fail closed in the
    frontend instead of rendering a different semantic.
11. The navigation runtime only accepted list/tree/kanban row actions, so
    newly exposed calendar/hierarchy/activity records could not be opened.
    Record activation now uses the same contract row action for all four
    collection surfaces.
12. Calendar/hierarchy/activity native views do not emit row buttons. The V2
    assembler now publishes a generic `open_form` row action only when the
    action's form view is available and supported, so event/record activation
    has a concrete target without granting access from presentation state.

## Verification

- `make ci.local.iteration`: PASS on the final merged-main candidate;
  59 affected targets executed, with no unmapped paths.
- Receipt:
  `.runtime/frontend-dev-validation/executions/20261129T233806Z-2309315-204039502/receipt.json`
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
- `make verify.frontend.action_surface_renderer_registry.unit`: PASS,
  including native `mode` normalization, optional color, and unsupported-scale
  fail-closed cases.
- `make verify.frontend.collection_row_action_identity.unit`: PASS, including
  calendar, hierarchy, and activity record activation.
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
