/**
 * Row activation identity must come from the contract's row placement.
 *
 * The backend `normalize_target_scope` collapses native placement (header /
 * toolbar / smart / row) into the closed V2 target-scope vocabulary, so header
 * actions also carry `targetScope: 'page'`.  A row-activation lookup that
 * accepts `targetScope === 'page'` therefore matches the first header action and
 * can navigate a row click to a header action's target.  These cases bind the
 * navigation runtime to the declared row placement instead.
 */
import assert from 'node:assert/strict';
import { isContractGapError } from '../src/app/contract/contractGap';
import { useActionViewActionPresentationRuntime } from '../src/app/action_runtime/useActionViewActionPresentationRuntime';
import { useActionViewContractActionButtonRuntime } from '../src/app/action_runtime/useActionViewContractActionButtonRuntime';
import { applyActionViewV2ButtonStatus } from '../src/app/runtime/actionViewContractActionRuntime';
import {
  ROW_PLACEMENT_WIDGET_ID,
  isRowNavigationAction,
  isRowPlacementAction,
  useActionViewNavigationRuntime,
} from '../src/app/action_runtime/useActionViewNavigationRuntime';

type Dict = Record<string, unknown>;

function rule(partial: Dict): Dict {
  return {
    actionId: 'action.placeholder',
    actionKey: 'placeholder',
    triggerType: 'click',
    sourceWidgetId: 'page.header',
    targetIds: [],
    dispatchMode: 'server',
    targetScope: 'page',
    refreshMode: 'partial',
    intent: 'execute',
    target: {},
    button: {},
    ...partial,
  };
}

const HEADER_HIJACK_TARGET = { route: '/f/other.model/999' };

const headerAction = rule({
  actionId: 'action.action_open_project_budgets',
  sourceWidgetId: 'page.header',
  target: HEADER_HIJACK_TARGET,
});

const rowAction = rule({
  actionId: 'action.open_form',
  actionKey: 'open_form',
  sourceWidgetId: ROW_PLACEMENT_WIDGET_ID,
  intent: 'open',
  target: {
    view_type: 'form',
    model: 'project.project',
    action_id: 348,
    menu_id: 501,
    record_entry: {
      model: 'project.project',
      record_id: '${id}',
      entry_intent: 'open',
      model_write_authority: true,
      action_id: 348,
      menu_id: 501,
    },
  },
});

const rowMethodAction = rule({
  actionId: 'action.action_open_actual_revenue_lines',
  actionKey: 'action_open_actual_revenue_lines',
  sourceWidgetId: ROW_PLACEMENT_WIDGET_ID,
  intent: 'execute_button',
  target: {},
  button: { name: 'action_open_actual_revenue_lines', type: 'object' },
});

function makeStore(actionRuleList: Dict[], viewType = 'list', buttonStatus?: Dict) {
  return {
    snapshot: {
      pageInfo: { viewType, model: 'project.project' },
      dataContract: { dataMeta: {} },
      actionContract: { actionRuleList, dependencyGraph: {} },
    },
    widgetsByFieldCode: new Map(),
    buttonStatusById: new Map(buttonStatus ? [[`btn.${rowAction.actionId}`, buttonStatus]] : []),
  } as unknown as Parameters<typeof useActionViewNavigationRuntime>[0]['actionContract']['value'];
}

type Push = Dict;

function drive(actionRuleList: Dict[], row: Dict, options?: { viewType?: string; editable?: boolean; collectionSemantic?: string; pushes?: Push[]; buttonStatus?: Dict }) {
  const pushes: Push[] = options?.pushes || [];
  const runtime = useActionViewNavigationRuntime({
    routeQueryMap: { value: { view_mode: 'list' } } as never,
    showHud: { value: true } as never,
    menuId: { value: 501 } as never,
    actionId: { value: 348 } as never,
    sceneKey: { value: 'entry.smart_construction_core.menu_user_role_assignment' } as never,
    actionContract: { value: makeStore(actionRuleList, options?.viewType || 'list', options?.buttonStatus) } as never,
    canEditRecord: { value: options?.editable === true } as never,
    collectionSemantic: { value: options?.collectionSemantic || '' } as never,
    resolvedModelRef: { value: 'project.project' } as never,
    modelRef: { value: 'project.project' } as never,
    routerPush: (target: unknown) => {
      pushes.push(target as Push);
      return Promise.resolve();
    },
  });
  runtime.handleRowClick(row);
  return pushes;
}

// 0. The placement predicate itself.
assert.equal(isRowPlacementAction(rowAction), true, 'row placement is a row action');
assert.equal(isRowPlacementAction(headerAction), false, 'header placement is not a row action');
assert.equal(isRowPlacementAction(null), false, 'missing action is not a row action');
assert.equal(isRowPlacementAction(undefined), false, 'undefined action is not a row action');
assert.equal(isRowPlacementAction({ sourceWidgetId: ' page.row ' }), true, 'placement id is trimmed');
assert.equal(isRowNavigationAction(rowAction), true, 'row navigation is distinguished from row buttons');
assert.equal(isRowNavigationAction(rowMethodAction), false, 'an object-method row button is not row activation');

for (const denial of [
  { allowed: false }, { enabled: false }, { disabled: true },
  { authorizationAllowed: false }, { businessAvailable: false },
]) {
  const pushes = drive([{ ...rowAction, ...denial }], { id: 10 }, { viewType: 'kanban' });
  assert.equal(pushes.length, 0, 'a denied card action must never request its target record');
}
assert.equal(drive([rowAction], { id: 10 }, {
  viewType: 'kanban', buttonStatus: { visible: false, disabled: true },
}).length, 0, 'row opening honors the final button status');

// 1. Header and object-method row actions declared before row navigation must
// never be chosen as the row-open target.
{
  const pushes = drive([headerAction, rowMethodAction, rowAction], { id: 10, model: 'project.project' });
  assert.equal(pushes.length, 1, 'a row click resolves exactly one target');
  assert.equal(pushes[0].name, 'page', 'row activation resolves the Scene page target');
  assert.deepEqual(pushes[0].params, { sceneKey: 'entry.smart_construction_core.menu_user_role_assignment' });
  assert.equal((pushes[0].query as Dict).record_id, '10', 'row activation opens the clicked record');
  assert.equal((pushes[0].query as Dict).render_profile, 'edit');
}

// 2. The row action's own declared target is still honored and materialized.
{
  const explicitRow = rule({
    actionId: 'action.open_form',
    sourceWidgetId: ROW_PLACEMENT_WIDGET_ID,
    intent: 'open',
    target: {
      scene_key: 'project.management',
      record_entry: {
        model: 'project.project',
        record_id: '${id}',
        entry_intent: 'explicit_readonly',
      },
    },
  });
  const pushes = drive([headerAction, explicitRow], { id: 10, model: 'project.project' });
  assert.equal(pushes.length, 1, 'declared row target resolves exactly one target');
  assert.equal(pushes[0].name, 'page');
  assert.deepEqual(pushes[0].params, { sceneKey: 'project.management' });
  const targetQuery = (pushes[0].query || {}) as Dict;
  assert.equal(targetQuery.record_id, '10', 'row target materializes the row id');
  assert.equal(targetQuery.render_profile, 'readonly');
}

// 3. Scene identity may live in the /s/:sceneKey path rather than query. The
// carry contract must still preserve it for default form and record redirects.
{
  const sceneKey = 'entry.smart_core.action_sc_platform_tenant_onboard_wizard';
  const runtime = useActionViewNavigationRuntime({
    routeQueryMap: { value: { action_id: 102 } } as never,
    showHud: { value: false } as never,
    menuId: { value: null } as never,
    actionId: { value: 102 } as never,
    sceneKey: { value: sceneKey } as never,
    actionContract: { value: null } as never,
    canEditRecord: { value: false } as never,
    collectionSemantic: { value: '' } as never,
    resolvedModelRef: { value: 'sc.platform.tenant.onboard.wizard' } as never,
    modelRef: { value: 'sc.platform.tenant.onboard.wizard' } as never,
    routerPush: () => Promise.resolve(),
  });
  assert.equal(
    runtime.resolveCarryQuery().scene_key,
    sceneKey,
    'path-owned Scene identity must survive form and record navigation',
  );
}

// 3. Collection record activation is not limited to table and card surfaces.
for (const viewType of ['calendar', 'hierarchy', 'activity']) {
  const pushes = drive([headerAction, rowAction], { id: 10, model: 'project.project' }, { viewType });
  assert.equal(pushes.length, 1, `${viewType} record activation resolves one target`);
  assert.equal(pushes[0].name, 'page', `${viewType} record activation opens the Scene page`);
  assert.equal((pushes[0].query as Dict).record_id, '10', `${viewType} record activation opens the clicked record`);
}

// 3. Without a declared row placement the runtime must not invent row identity.
{
  const pushes: Push[] = [];
  drive([headerAction], { id: 10, model: 'project.project' }, { pushes });
  assert.equal(pushes.length, 0, 'header-only contracts must not invent row identity');
}

// 4. Row placement is only consumed on collection view types.
{
  const pushes: Push[] = [];
  drive([headerAction, rowAction], { id: 10, model: 'project.project' }, { viewType: 'form', pushes });
  assert.equal(pushes.length, 0, 'form contracts do not expose a collection row action');
}

// 5. A hierarchical worksheet consumes the same declared row target as every
// other collection presentation. Presentation semantics never bypass the action.
{
  const pushes = drive(
    [headerAction, rowAction],
    { id: 10, model: 'project.project' },
    { collectionSemantic: 'hierarchical_worksheet' },
  );
  assert.equal(pushes.length, 1, 'hierarchical rows resolve one declared target');
  assert.equal(pushes[0].name, 'page');
  assert.equal((pushes[0].query as Dict).record_id, '10');
}

// 6. A row containing only object-method buttons remains clickable only through
// its declared buttons; the row itself does not fabricate a navigation.
{
  const pushes: Push[] = [];
  drive([rowMethodAction], { id: 10, model: 'project.project' }, { pushes });
  assert.equal(pushes.length, 0, 'method-only row actions do not create a row-open route');
}

// 7. A native row-open action without a complete target stops before routing.
{
  const incompleteRow = rule({
    actionId: 'action.open_form',
    actionKey: 'open_form',
    sourceWidgetId: ROW_PLACEMENT_WIDGET_ID,
    intent: 'open',
    target: { view_type: 'form' },
  });
  const pushes: Push[] = [];
  assert.throws(
    () => drive([incompleteRow], { id: 10, model: 'project.project' }, { pushes }),
    isContractGapError,
  );
  assert.equal(pushes.length, 0, 'an incomplete row target cannot fall back to model/id inference');
}

// 8. A row action that explicitly targets a contextual scene carries the
// declared target query through materialization.
{
  const sceneRow = rule({
    actionId: 'action.open_project_dashboard',
    sourceWidgetId: ROW_PLACEMENT_WIDGET_ID,
    intent: 'open_scene',
    target: {
      route: '/s/project.management',
      scene_key: 'project.management',
      query: { project_id: '${id}' },
    },
  });
  const pushes = drive([sceneRow], { id: 10, model: 'project.project' }, { viewType: 'kanban' });
  assert.equal(pushes.length, 1, 'scene row target resolves one navigation');
  assert.equal(pushes[0].name, 'page', 'scene row target resolves the Scene page');
  assert.deepEqual(pushes[0].params, { sceneKey: 'project.management' });
  assert.equal((pushes[0].query as Dict).project_id, '10', 'scene row query materializes the clicked row id');
}

console.log('[OK] collection row action identity: 9 cases');

// An existing malformed formal declaration cannot be rescued by either fallback.
let formalBoundaryCases = 0;
for (const recordEntry of [
  { model: 'project.project', record_id: 10 },
  { record_id: 10, entry_intent: 'explicit_readonly' },
  { model: 'project.project', entry_intent: 'explicit_readonly' },
  null,
]) {
  for (const fallback of [
    { model: 'project.project', record_id: 10, open_intent: 'process', model_write_authority: true },
    { route: '/r/project.project/10' },
  ]) {
    const pushes: Push[] = [];
    const action = rule({ ...rowAction, target: { ...fallback, record_entry: recordEntry } });
    assert.throws(() => drive([action], { id: 10, model: 'project.project' }, { pushes }), isContractGapError);
    assert.equal(pushes.length, 0, 'contract gap must stop before router publication');
    formalBoundaryCases += 1;
  }
}
for (const target of [
  { model: 'project.project', record_id: 10, open_intent: 'process', model_write_authority: true },
  { route: '/r/project.project/10' },
] as const) {
  const pushes: Push[] = [];
  assert.throws(
    () => drive([rule({ ...rowAction, target })], { id: 10, model: 'project.project' }, { pushes }),
    isContractGapError,
  );
  assert.equal(pushes.length, 0, 'legacy row carriers stop before router publication');
  formalBoundaryCases += 1;
}
console.log(`[OK] row formal carrier stop boundary: ${formalBoundaryCases} cases`);


const rowCommand = rule({
  ...rowMethodAction,
  actionKey: 'activate',
  sourceChannel: 'native_tree_row_action',
  executionScope: 'record',
  backendIdentity: 'native.button.activate',
  visible: { attrs: { invisible: { kind: 'not', expr: { kind: 'field_truthy', field: 'released' } } } },
  allowed: true,
  entitlementEvaluated: true,
  enabled: true,
  disabled: false,
});
const commandStore = makeStore([rowCommand]);
const { toContractActionButton } = useActionViewContractActionButtonRuntime({
  selectedIds: { value: [] }, resolvedModelRef: { value: 'project.project' }, modelRef: { value: '' },
  pageText: (_key, fallback) => fallback,
  isActionViewNumericToken: () => false,
  hasActionViewNoiseMarker: () => false,
  normalizeSceneActionProtocol: () => null,
  parseContractContextRaw: value => value && typeof value === 'object' ? value as Dict : {},
  normalizeActionKind: value => String(value || ''),
  toPositiveInt: () => null,
  detectObjectMethodFromActionKey: (_key, value) => value,
});
const runtime = useActionViewActionPresentationRuntime({
  actionContract: { value: commandStore } as never,
  toContractActionButton: (row, dedup) => applyActionViewV2ButtonStatus(toContractActionButton(row, dedup), {
    'btn.activate': { btnId: 'btn.activate', backendIdentity: 'native.button.activate', visible: true, disabled: false },
  }),
  resolveContractActionPresentation: () => { throw new Error('row commands must not need toolbar placement'); },
  pageText: (_key, fallback) => fallback,
});
assert.equal(runtime.collectionToolbarActions.value.length, 0);
assert.equal(runtime.resolveCollectionRowActions({ id: 1, released: true })[0]?.selection, 'none');
assert.deepEqual(runtime.resolveCollectionRowActions({ id: 2, released: false }), []);
assert.deepEqual(runtime.resolveCollectionRowActions({ id: 3 }), []);
console.log('Native row commands require authorization, current row facts and no selection');
