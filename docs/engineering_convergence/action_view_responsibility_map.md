# Action View Responsibility Map

Date: 2026-08-08
Owner: Frontend owner
Target file: `frontend/apps/web/src/views/ActionView.vue`
Current size: 3,692 lines
Phase: Stage 6 business category create nav query split

## Purpose

`ActionView.vue` is the route-level shell for action, list, kanban, scene, and
activity surfaces. It consumes page/action/list contracts, route query state,
session menu state, and scene state, then renders action surfaces, runs list
preferences, executes batch/action commands, and keeps route state in sync.

It must remain an orchestration shell. It may coordinate contracts, route
updates, and user feedback, but it must not become the source of backend
permission truth, field order truth, action executability, Odoo model semantics,
or industry-owned business rules.

## Route Entry

| Entry point | Responsibility | Boundary |
| --- | --- | --- |
| `ActionView.vue` | Route component for action/list/kanban/scene surfaces. | May orchestrate route state, session state, page contracts, and view runtimes. |
| `usePageContract('action')` | Consumes action-page contract text, actions, sections, and targets. | Contract consumption only; no local permission invention. |
| `useActionPageModel` | Builds the current action-page view model from records, contracts, and runtime state. | View-model assembly; no API writes. |
| `useActionViewActionRuntime` | Executes declared action commands and applies navigation, feedback and refresh while the initiating collection query owns the operation. | Keep dispatch and asynchronous settlement together. |
| `useHierarchyCommandRuntime` | Matches hierarchy command placements to the current page action rule and validates the selected row. | Hierarchy renderers supply selection and their read callback. ActionView owns dispatch, dialogs, feedback and the refresh policy. |

## Responsibility Bands

| Band | Current responsibility | Extraction direction |
| --- | --- | --- |
| Template composition | Status panels, action toolbar, quick filters, group summary, list surface, kanban surface, and empty/error states. | Keep as page template until smaller surface components have behavioral coverage. |
| Page contract and session binding | `usePageContract('action')`, session menu tree, action meta, scene identity, and section text/style contracts. | Keep contract consumption explicit in the route shell. |
| Route/query runtime | Route preset application, activity route key, menu/action/scene query sync, group/filter/view route sync, and reload sequencing. | Extract only pure route-query builders first. |
| Contract/list/kanban state | Records, totals, aggregates, list columns, kanban fields, group rows, and `useActionPageModel` view model. | Keep state in the page until model tests cover list and kanban projections. |
| Selection and batch actions | Selected IDs, if-match/idempotency maps, archive/activate/delete policy, batch feedback, and refresh. | Do not move mutation transaction yet. Extract pure guard/request builders only. |
| Contract actions and navigation | Header actions, focus actions, create record flow, business category picker, internal route navigation, external URL navigation. | Keep navigation side effects at current boundary. |
| List preferences | Visibility/order/width load, save, optimistic status, timer cleanup, and preference policy application. | Extract pure normalization and scope builders before moving API calls. |
| Lifecycle and error state | Mounted load, menu-only redirect, generic record-context event listener, route watches, retained route full path, render error state. | Keep watch/reload chain in page until regression coverage exists. |
| Activity runtime query normalization | The `normalizeActivityRuntimeRouteQuery` helper projects the committed route into restorable list state. | Pure helper in `activityRuntimeQuery.ts`, shared by tab state and durable session storage. |
| Activity route restoration | The `mergeActivityRuntimeRouteQuery` helper overlays stored list-state keys when reopening an activity. | Shares normalization with persistence and preserves the activity's base route identity. |
| Activity route key builder | `buildActionActivityRouteKey` builds the action/menu activity runtime key from route params and query values. | Pure helper in `actionViewRouteRuntime.ts`; page remains responsible for reading route state. |
| Button status projection | `applyActionViewV2ButtonStatus` maps V2 button status onto action presentation buttons and requires a unique executable status for a native command. | Pure helper in `actionViewContractActionRuntime.ts`; page remains responsible for collecting the current contract status map. |
| Business category create query | `buildBusinessCategoryCreateNavQuery` maps create-picker category metadata into navigation query defaults. | Pure helper in `navigationContext.ts`; page remains responsible for `resolveCarryQuery` and router navigation. |

## Current Side-Effect Boundaries

These functions own side effects today and should not be moved as a batch:

| Boundary | Side effect |
| --- | --- |
| `openCreateRecordWithBusinessCategory` | Builds create-route query and opens the business category flow. |
| `openCreateRecord` | Performs create navigation through `router.push`. |
| `handleSceneBlockAction` | Runs scene block action routing and external navigation. |
| `runBatchPolicyAction` | Validates the current selection capability and intent, binds delete preflight to the selected records and scope, and settles only the confirmed response within the owning query. |
| `handleSaveFavorite` and `handleDeleteFavorite` | Execute the declared favorite mutation and distinguish its result from refresh. `captureFavoriteRefresh` owns the committed collection route and list load. |
| `useActionViewCollectionActionRuntime` and `NativeImportWizard` | The collection supplies the current query and capability authority. The wizard gates the native request chain and confirms matching execution receipts. The collection reports committed results and refresh failures separately. |
| `applyRoutePatchAndReload` | Applies route patches and triggers reload. |
| `syncRouteStateAndReload` | Synchronizes route state and triggers reload. |
| `restartLoadWithRouteSync` | Restarts load after route-sync decisions. |
| `loadListColumnPreference` | Owned by the scoped preference runtime: `createScopedPreferenceRuntime` in `app/runtime/scopedPreferenceRuntime.ts` performs the load/queue, `app/runtime/listPreferenceProjection.ts` reads and projects the stored preference, and ActionView wires the committed request context and applies the projected state. An in-flight projection keeps the current preference lookup, and settled policy changes invalidate it. |
| `handleListColumnVisibilityChange` | Saves visibility preference changes. |
| `handleListColumnOrderChange` | Saves column order preference changes. |
| `handleListColumnWidthsChange` | Saves column width preference changes and updates timer-backed status. |
| Record favorite | The collection renders the published favorite value. A list-level versioned write declaration is required before exposing an edit action. |
| `redirectMenuOnlyRouteIfNeeded` | Resolves menu-only routes and performs canonical `router.replace` navigation. |
| `onMounted` and route watches | Own initial load, record-context listener, route reloads, and cleanup. |

Side-effect tokens intentionally tracked by the guard include `router.push`,
`router.replace`, `window.open`, `window.location.assign`, and
`RECORD_CONTEXT_CHANGED_EVENT`.

## Do Not Move Yet

Do not move these responsibilities before behavior coverage exists:

- route navigation transactions;
- batch mutation transactions;
- list preference load/save transactions;
- record favorite mutation;
- lifecycle/watch record-context reload chain;
- external navigation with `window.open` and `window.location.assign`;
- menu-only redirect and canonical route replacement;
- action runtime execution through `useActionViewActionRuntime`.

## Stage 1 Target

Stage 1 is complete:

- document the current responsibility bands and side-effect boundaries;
- add a guard so the map remains connected to `ci.local.quick`;
- do not move router, API, session, lifecycle, or window side effects.

## Stage 2 Target

Stage 2 is complete:

- `activityRuntimeQuery.ts` owns the pure
  `normalizeActivityRuntimeRouteQuery` helper;
- `ActionView.vue` imports the helper and keeps only session write
  orchestration in `updateActivityRuntimeQueryFromRoute` and
  `syncRouteListState`;
- no router, API, session, lifecycle, window, or notification side effects were
  moved.

## Stage 3 Target

Stage 3 is complete:

- `ActionView.vue` persists activity list state from the committed route once.
  Route preset changes request navigation using the existing synchronization runtime;
- `activityRuntimeQuery.ts` owns normalization and restoration for durable
  activity query state;
- `ActionView.vue` is locked at `<=3736` lines;
- no router, API, session, lifecycle, window, or notification side effects were
  moved.

## Stage 4 Target

Stage 4 is complete:

- `actionViewRouteRuntime.ts` also owns the pure
  `buildActionActivityRouteKey` helper;
- `ActionView.vue` keeps `currentActionActivityRouteKey` as route-read
  orchestration only;
- `ActionView.vue` is locked at `<=3735` lines;
- no router, API, session, lifecycle, window, or notification side effects were
  moved.

## Stage 5 Target

Stage 5 is complete:

- `actionViewContractActionRuntime.ts` owns the pure
  `stableActionContractId`, `resolveActionViewV2ButtonStatus`, and
  `applyActionViewV2ButtonStatus` helpers;
- `ActionView.vue` keeps only presentation runtime wiring and current contract
  status collection;
- `ActionView.vue` is locked at `<=3695` lines;
- no router, API, session, lifecycle, window, or notification side effects were
  moved.

## Stage 6 Target

Stage 6 is complete:

- `navigationContext.ts` owns the pure
  `buildBusinessCategoryCreateNavQuery` helper;
- `ActionView.vue` keeps `createRouteQueryForBusinessCategory` as carry-query
  orchestration only;
- `ActionView.vue` is locked at `<=3673` lines; the generic record-context convergence is the current no-growth baseline;
- no router, API, session, lifecycle, window, or notification side effects were
  moved.

The next candidate after this stage remains pure route-query/state builder
extraction only. That extraction must not import Vue Router, call API helpers,
read session state directly, or emit notifications.

## Stage 7 Re-baseline (2026-09-03)

Stage 6 baseline was superseded by merged product work (payment request
product journey, project intake floorplan, authoritative form titles,
collaboration user search):

- `ActionView.vue` is locked at `<=3756` lines; the file is tracked as P1
  extraction debt in `split_plan_queue.md` and must not grow further;
- the next extraction candidate remains pure route-query/state builders
  only, with no router, API, session, lifecycle, window, or notification
  side effects moved.

## Stage 8 Re-baseline (2026-09-10)

The frontend page-experience iteration added authoritative page-identity
ownership checks, list-preference policy enforcement, and routed-page gutter
settlement without moving transaction or navigation ownership:

- `ActionView.vue` is locked at `<=3769` lines and remains tracked as P1
  extraction debt in `split_plan_queue.md`;
- future work must modify existing owned paths or extract responsibilities
  rather than increasing the route orchestration shell.

## Stage 9 Re-baseline (2026-09-21)

The field-semantics authority iteration (`utils/fieldSemantics.ts`) removed the
locally hard-coded boolean text from the action-view group cell label path:
the view now consumes the authority constants instead of the `是`/`否` literals
so that collection, record, and form surfaces cannot diverge again:

- `ActionView.vue` is locked at `<=3770` lines and remains tracked as P1
  extraction debt in `split_plan_queue.md`;
- the single added line is the authority import; no responsibility, side
  effect, or orchestration branch was moved or added;
- future work must still modify existing owned paths or extract
  responsibilities rather than increasing the route orchestration shell.

## Stage 10 Favorites and Menu Redirect Split (2026-10-18)

Favorites persistence and menu-only redirect behavior moved out of the route
shell without changing their transaction or navigation ownership:

- `useActionViewFavoriteRuntime.ts` owns saved-search save/delete refresh
  sequencing, stale-contract guards, and favorite capability checks;
- `useActionViewMenuRedirectRuntime.ts` owns menu-tree leaf/redirect resolution
  and entry-target route navigation;
- `ActionView.vue` keeps only the runtime composition and template bindings;
- `ActionView.vue` is locked at `<=3692` lines and remains tracked as P1
  extraction debt in `split_plan_queue.md`.

## Verification Gaps

Before moving transaction-heavy methods, add or confirm behavior coverage for:

- route preset clear/apply behavior;
- group/filter/view route sync and reload ordering;
- batch action busy/success/error cleanup;
- list preference load/save/error behavior and timer cleanup;
- menu-only redirect and fallback label resolution;
- record-context event reload behavior;
- create-with-business-category query preservation;
- action external navigation with `window.open`;
- action external replacement with `window.location.assign`;
- record favorite optimistic write rollback.

## Invariants

- The frontend must not infer backend permission truth.
- Action/list/page contracts remain the source for action executability, field
  visibility, and column order.
- `ActionView.vue` remains a route shell; composables may own pure state and
  pure builders where boundaries are clear.
- No migration, model, permission, or industry semantic rule belongs in this
  frontend shell.
- Every extraction must preserve route query aliases, reload order, feedback,
  busy/error cleanup, and external navigation behavior.
