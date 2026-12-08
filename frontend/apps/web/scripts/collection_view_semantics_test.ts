import assert from 'node:assert/strict';
import {
  requireEmbeddedFieldDescriptor,
  collectOne2manyDraftValidationFromRows,
  createOne2manyDraftRow,
  initOne2manyRowsFromRelationSource,
  isOne2manyEmptyValue,
  mergeOne2manyHydratedRecords,
  one2manyColumnDisplayValue,
  one2manyColumnInputValue,
  one2manyColumnsFromSubview,
  one2manyDataFieldNames,
  one2manyRowCollectionIdentity,
  one2manyRowLabelFromPrimary,
  one2manyRowActionsFromSubview,
  resolveOne2manyRowColumnBehavior,
  resolveOne2manyColumnInvisible,
  selectOne2manySubview,
  setOne2manyDraftRowField,
} from '../src/pages/contractForm/one2manyUtils';
import {
  detailCollectionColumnPresentation,
  detailCollectionMobileColumnSplit,
} from '../src/components/professional-fields/professionalDetailCollectionModel';
import {
  resolveActionCollectionPresentation,
  resolveActionViewDefaultMode,
  resolveGroupedCollectionPresentation,
  resolveActionViewAvailableModes,
  resolveRenderableActionViewMode,
} from '../src/app/contracts/actionViewSurfaceContract';
import { resolvePreferredActionViewMode } from '../src/app/runtime/actionViewContractLoadRuntime';
import {
  buildCollectionRouteQuery,
  groupCollectionRecords,
  resolveResponsiveCollectionPresentation,
} from '../src/app/runtime/collectionViewRuntime';
import { collectionContextStorageKey, resolveCollectionAnchorId } from '../src/app/action_runtime/useCollectionViewContextRuntime';
import { buildActionViewRowClickTarget, resolveCollectionWriteAuthority, shouldUseCanonicalCollectionDetail } from '../src/app/runtime/actionViewInteractionRuntime';
import { pickContractNavQuery } from '../src/app/navigationContext';
import { extractKanbanFieldsFromContract } from '../src/app/action_runtime/useActionViewContractShapeRuntime';
import { resolveListSemanticDependencyFields } from '../src/app/action_runtime/useActionViewLoadRequestRuntime';
import { resolveLoadKanbanFieldApplyState } from '../src/app/runtime/actionViewLoadViewFieldStateRuntime';
import { useActionViewModeRuntime } from '../src/app/action_runtime/useActionViewModeRuntime';
import { resolveDesktopListCandidates } from '../src/pages/listPage/listColumnVisibility';
import { resolveCollectionEmptyStateKind } from '../src/app/presentation/collectionEmptyStatePresentation';
import type { ContractV2NormalizedStore } from '../src/app/contracts/v2/types';

function normalizedCollectionContract(
  viewType: string,
  collectionPresentation: Record<string, unknown>,
  fieldCodes: string[] = [],
): ContractV2NormalizedStore {
  const widgets = fieldCodes.map((fieldCode) => ({ fieldCode }));
  return {
    snapshot: {
      pageInfo: { viewType },
      layoutContract: { listProfile: { collection_presentation: collectionPresentation } },
    },
    widgetsByFieldCode: new Map(widgets.map((widget) => [widget.fieldCode, widget])),
  } as unknown as ContractV2NormalizedStore;
}

const cardContract = normalizedCollectionContract('tree,kanban,form', {
  semantic: 'card', label: '卡片', group_field: null, capabilities: { grouped_lanes: false },
});
const workflowContract = normalizedCollectionContract('kanban,tree,form', {
  semantic: 'workflow_board', label: '流程看板', group_field: 'state', capabilities: { grouped_lanes: true },
});
const nativeActionView = (viewType: string, overrides: Record<string, unknown> = {}) => ({
  viewType,
  viewId: viewType === 'tree' ? 11 : viewType === 'kanban' ? 12 : 13,
  viewXmlId: `demo.${viewType}`,
  actionViewSequence: viewType === 'tree' ? 1 : viewType === 'kanban' ? 2 : 3,
  surfaceRole: viewType === 'form' ? 'record_detail' : 'collection',
  selectable: viewType !== 'form',
  projectionStatus: 'ready',
  rendererStatus: 'ready',
  reasonCode: '',
  profile: viewType,
  ...overrides,
});
const nativeActionContract = {
  ...cardContract,
  snapshot: {
    ...cardContract.snapshot,
    nativeActionContract: {
      viewSet: {
        defaultViewType: 'kanban',
        activeViewType: 'tree',
        orderedViews: [
          nativeActionView('tree'),
          nativeActionView('kanban'),
          nativeActionView('graph', { viewId: 14, viewXmlId: 'demo.graph' }),
          nativeActionView('gantt', { viewId: 15, viewXmlId: 'demo.gantt', rendererStatus: 'unsupported' }),
          nativeActionView('form'),
        ],
      },
    },
  },
} as unknown as ContractV2NormalizedStore;

// fresh_project_ledger_defaults_to_table
assert.equal(resolvePreferredActionViewMode({
  contractViewTypeRaw: 'tree,kanban,form', metaViewModesRaw: 'tree,kanban,form',
  contract: cardContract, routeViewModeRaw: '', currentPreferredViewModeRaw: '',
}), 'tree');

// table_and_card_modes_available; detail/form is intentionally not a collection mode.
assert.deepEqual(resolveActionViewAvailableModes({
  contractViewTypeRaw: 'tree,kanban,form', metaViewModesRaw: '', contract: cardContract,
}), ['tree', 'kanban']);
assert.deepEqual(resolveActionViewAvailableModes({
  contractViewTypeRaw: 'tree,kanban,graph,gantt,form',
  metaViewModesRaw: 'tree,kanban,graph,gantt,form',
  contract: nativeActionContract,
}), ['tree', 'kanban', 'graph']);
assert.equal(resolveActionViewDefaultMode(nativeActionContract), 'kanban');
assert.equal(
  resolveRenderableActionViewMode('pivot', ['tree', 'kanban', 'graph'], 'kanban', true),
  'kanban',
  'an unlisted persisted mode must fall back to the native Action default',
);
assert.equal(
  resolveRenderableActionViewMode('tree', [], 'form', true),
  '',
  'an empty native View Set must not fall back to an implicit collection mode',
);
const preferredMode = { value: '' };
const currentMode = { value: 'tree' };
const switchableModes = { value: ['tree', 'kanban'] };
let modeLoads = 0;
const { switchViewMode } = useActionViewModeRuntime({
  strictContractMode: { value: true },
  strictViewModeLabelMap: { value: {} },
  pageText: (_key, fallback) => fallback,
  preferredViewMode: preferredMode,
  viewMode: currentMode,
  availableViewModes: switchableModes,
  normalizeActionViewMode: (raw) => String(raw || '').trim().toLowerCase(),
  resolveActionViewModeLabel: ({ mode }) => mode,
  contract: { value: nativeActionContract },
  load: async () => { modeLoads += 1; },
});
switchViewMode('graph');
assert.equal(preferredMode.value, '', 'a mode excluded by nativeActionContract must not be selected');
assert.equal(modeLoads, 0);
switchViewMode('kanban');
assert.equal(preferredMode.value, 'kanban');
assert.equal(modeLoads, 1);

const emptyPreferredMode = { value: '' };
const emptyModeLoads = { value: 0 };
const { switchViewMode: switchEmptyViewMode } = useActionViewModeRuntime({
  strictContractMode: { value: true },
  strictViewModeLabelMap: { value: {} },
  pageText: (_key, fallback) => fallback,
  preferredViewMode: emptyPreferredMode,
  viewMode: { value: 'form' },
  availableViewModes: { value: [] },
  normalizeActionViewMode: (raw) => String(raw || '').trim().toLowerCase(),
  resolveActionViewModeLabel: ({ mode }) => mode,
  contract: { value: nativeActionContract },
  load: async () => { emptyModeLoads.value += 1; },
});
switchEmptyViewMode('tree');
assert.equal(emptyPreferredMode.value, '', 'an empty native View Set must reject every collection switch');
assert.equal(emptyModeLoads.value, 0);

// card_label_not_workflow_board
assert.equal(resolveActionCollectionPresentation(cardContract, 'kanban').label, '卡片');

// workflow_board_requires_group_semantics
assert.deepEqual(resolveActionCollectionPresentation(workflowContract, 'kanban'), {
  semantic: 'workflow_board', label: '流程看板', groupField: 'state', groupedLanes: true, config: {},
});
assert.equal(groupCollectionRecords([
  { id: 1, state: ['draft', '草稿'] }, { id: 2, state: ['done', '完成'] }, { id: 3, state: ['draft', '草稿'] },
], 'state').length, 2);
assert.equal(resolveGroupedCollectionPresentation(
  resolveActionCollectionPresentation(cardContract, 'kanban'), 'state',
).semantic, 'workflow_board');
assert.deepEqual(extractKanbanFieldsFromContract(
  normalizedCollectionContract('kanban', {}, ['name', 'lifecycle_state']),
), ['name', 'lifecycle_state']);
assert.deepEqual(resolveListSemanticDependencyFields([
  { display_field: 'request_amount_display', currency_field: 'currency_id' },
  { display_field: 'partner_id', currency_field: '' },
], ['name', 'request_amount_display']), ['currency_id']);
const inlineNativeSubview = { tree: { columns: [{ name: 'partner_id' }], column_occurrences: [
  {
    name: 'partner_id', field_type: 'many2one', native_locator: '/form/field[1]/tree[1]/field[1]', occurrence_index: 1,
    attributes: { string: 'Billing Partner' }, modifiers: { readonly: false }, relation_active_actions: { write: true },
  },
  {
    name: 'partner_id', field_type: 'many2one', native_locator: '/form/field[1]/tree[1]/field[2]', occurrence_index: 2,
    attributes: { string: 'Delivery Partner' }, relation_active_actions: { write: false },
  },
] } };
const inlineSelectedSubview = selectOne2manySubview(
  { tree: { columns: ['display_name'] } },
  inlineNativeSubview,
);
assert.equal(inlineSelectedSubview, inlineNativeSubview);
const inlineOccurrenceColumns = one2manyColumnsFromSubview(inlineSelectedSubview, () => null);
assert.equal(inlineOccurrenceColumns.length, 2);
assert.deepEqual(inlineOccurrenceColumns.map((column) => ({
  key: column.key, name: column.name, label: column.label, readonly: column.readonly,
})), [
  { key: '/form/field[1]/tree[1]/field[1]', name: 'partner_id', label: 'Billing Partner', readonly: true },
  { key: '/form/field[1]/tree[1]/field[2]', name: 'partner_id', label: 'Delivery Partner', readonly: true },
]);
const temporalOccurrenceColumns = one2manyColumnsFromSubview({
  tree: {
    columns: [{ name: 'date_request' }],
    column_occurrences: [{
      name: 'date_request',
      field_type: 'date',
      temporal: { kind: 'date', timezoneAuthority: 'not_applicable' },
      native_locator: '/form/field[1]/tree[1]/field[1]',
      occurrence_index: 1,
    }],
  },
}, () => null);
assert.deepEqual(
  temporalOccurrenceColumns[0]?.temporal,
  { kind: 'date', timezoneAuthority: 'not_applicable' },
  'a declared occurrence keeps temporal authority while the relation descriptor is still loading',
);
assert.throws(
  () => one2manyColumnsFromSubview({
    tree: {
      columns: [{ name: 'date_request' }],
      column_occurrences: [{
        name: 'date_request',
        field_type: 'date',
        temporal: { kind: 'datetime', timezoneAuthority: 'not_applicable' },
      }],
    },
  }, () => null),
  { name: 'ContractGapError' },
  'an invalid occurrence temporal fails closed instead of silently falling back to a descriptor',
);
assert.equal(one2manyColumnsFromSubview({ tree: { columns: [], column_occurrences: inlineNativeSubview.tree.column_occurrences } }, () => null).length, 0);
const selectionColumn = {
  name: 'state', label: '状态', ttype: 'selection', required: false,
  selection: [['draft', '草稿'], ['won', '已中标']] as Array<[string, string]>,
};
assert.equal(one2manyColumnDisplayValue(selectionColumn, 'won'), '已中标');
assert.equal(
  one2manyRowLabelFromPrimary('state', {
    key: 'selection-label', id: 0, isNew: true, removed: false, dirty: true, dirtyFields: [],
    values: { state: 'won' },
  }, [selectionColumn]),
  '已中标',
  'relation-card identity must use the authoritative selection label instead of leaking its storage key',
);
assert.throws(
  () => one2manyColumnDisplayValue(selectionColumn, 'unknown'),
  { name: 'ContractGapError' },
  'an unknown selection value must fail closed instead of leaking its storage key',
);
const many2oneColumn = { name: 'partner_id', label: '往来单位', ttype: 'many2one', required: false };
assert.deepEqual(
  detailCollectionColumnPresentation(many2oneColumn, 7, true),
  { width: 260, align: 'left', ellipsis: true },
  'a late relation column must retain readable width and a supported readonly truncation affordance',
);
assert.deepEqual(
  detailCollectionColumnPresentation({ name: 'amount', label: '金额', ttype: 'monetary', required: false }, 3, true),
  { width: 140, align: 'right', ellipsis: false },
  'amount columns must keep their compact numeric presentation',
);
const mobileColumns = Array.from({ length: 8 }, (_, index) => ({
  name: `column_${index + 1}`,
  label: `第 ${index + 1} 列`,
  ttype: index === 5 ? 'monetary' : 'char',
  required: false,
}));
assert.deepEqual(
  detailCollectionMobileColumnSplit(mobileColumns),
  { primary: mobileColumns.slice(0, 6), additional: mobileColumns.slice(6) },
  'mobile detail cards preserve source order and keep trailing auxiliary facts behind an actionable disclosure',
);
assert.equal(one2manyColumnDisplayValue(many2oneColumn, [10, '德阳市某产业发展有限公司']), '德阳市某产业发展有限公司');
assert.equal(one2manyColumnDisplayValue(many2oneColumn, { id: 10, display_name: '德阳市某产业发展有限公司' }), '德阳市某产业发展有限公司');
assert.equal(one2manyColumnDisplayValue(many2oneColumn, 10), '', 'bare many2one ids must fail closed instead of leaking into product text');
const writableMany2oneColumns = one2manyColumnsFromSubview({ tree: { columns: [{
  name: 'partner_id', label: '往来单位', ttype: 'many2one', required: true, readonly: false,
}] } }, () => ({
  type: 'many2one', relation: 'res.partner', required: true,
  relationEntry: { model: 'res.partner', can_read: true },
}));
assert.equal(writableMany2oneColumns[0]?.readonly, false, 'readable relation columns may only become writable through the child field contract');
assert.equal(writableMany2oneColumns[0]?.relationReadable, true);
const blockedMany2oneColumns = one2manyColumnsFromSubview({ tree: { columns: [{
  name: 'partner_id', label: '往来单位', ttype: 'many2one', required: true, readonly: false,
}] } }, () => ({ type: 'many2one', relation: 'res.partner', required: true }));
assert.equal(blockedMany2oneColumns[0]?.readonly, true, 'missing relation-entry authority must remain read-only');
const many2manyColumn = { name: 'tag_ids', label: '标签', ttype: 'many2many', required: false };
assert.equal(one2manyColumnDisplayValue(many2manyColumn, [[2, '重点'], { id: 3, name: '在建' }]), '重点、在建');
assert.equal(one2manyColumnDisplayValue(many2manyColumn, [2, 3]), '', 'bare many2many ids must fail closed instead of leaking into product text');
const unresolvedRows = initOne2manyRowsFromRelationSource({ source: [2], relationOptions: [], primary: 'display_name' });
assert.equal(unresolvedRows[0]?.values.display_name, '', 'unresolved one2many records must not synthesize #id labels');
const syntheticOptionRows = initOne2manyRowsFromRelationSource({
  source: [2], relationOptions: [{ id: 2, label: '#2' }], primary: 'display_name',
});
assert.equal(syntheticOptionRows[0]?.values.display_name, '', 'synthetic relation option labels must fail closed');
mergeOne2manyHydratedRecords({
  rows: unresolvedRows,
  columns: [{ name: 'display_name', label: '名称', ttype: 'char', required: false }],
  records: [{ id: 2, display_name: false }],
});
assert.equal(unresolvedRows[0]?.values.display_name, false, 'hydration must preserve the authoritative empty value without restoring #id text');
const schemaSelectionColumns = one2manyColumnsFromSubview({ tree: {
  columns: ['state'],
  columns_schema: [{ name: 'state', label: '状态', type: 'selection', selection: [
    { value: 'submitted', label: '已提交' }, { value: 'won', label: '中标' },
  ] }],
} }, (name) => name === 'completion_ratio'
  ? { unit: { kind: 'percent', code: 'percent', label: '%' } }
  : null);
assert.deepEqual(schemaSelectionColumns[0], {
  name: 'state', label: '状态', ttype: 'selection', required: false, readonly: false,
  selection: [['submitted', '已提交'], ['won', '中标']],
});
assert.equal(one2manyColumnDisplayValue(schemaSelectionColumns[0], 'submitted'), '已提交');
assert.equal(one2manyColumnDisplayValue({
  name: 'amount',
  label: '金额',
  ttype: 'monetary',
  required: false,
  digits: [16, 0],
}, 3260000), '3,260,000');
assert.equal(one2manyColumnDisplayValue({ name: 'quantity', label: '数量', ttype: 'float', required: false, digits: [16, 2] }, 1280.5), '1,280.50');
const percentageColumns = one2manyColumnsFromSubview({ tree: {
  columns: [{ name: 'completion_ratio', label: '完成率', type: 'float' }],
  columns_schema: [{
    name: 'completion_ratio', label: '完成率', type: 'float', widget: 'percentage',
    component_key: 'sc.value.percentage',
  }],
  column_occurrences: [{
    name: 'completion_ratio', field_type: 'float', widget: 'percentage', digits: [16, 4],
    attributes: { widget: 'percentage' }, modifiers: {},
  }],
} }, (name) => name === 'completion_ratio'
  ? { unit: { kind: 'percent', code: 'percent', label: '%' } }
  : null);
assert.equal(percentageColumns[0]?.componentKey, 'sc.value.percentage');
assert.deepEqual(percentageColumns[0]?.digits, [16, 4]);
assert.equal(one2manyColumnDisplayValue(percentageColumns[0]!, 12.5), '12.5000%');
assert.equal(
  one2manyColumnDisplayValue({ name: 'precision_quantity', label: '数量', ttype: 'float', required: false, digits: [16, 6] }, 1280.5),
  '1,280.500000',
);
const monetaryColumns = one2manyColumnsFromSubview({ tree: {
  columns: [{ name: 'amount', label: '金额', type: 'monetary' }],
  column_occurrences: [{
    name: 'amount', field_type: 'monetary', currency_field: 'currency_id', digits: [16, 2],
    attributes: {}, modifiers: {},
  }],
} }, () => null);
assert.deepEqual(monetaryColumns[0]?.digits, [16, 2]);
assert.equal(monetaryColumns[0]?.currencyField, 'currency_id');
assert.deepEqual(one2manyDataFieldNames(monetaryColumns), ['amount', 'currency_id']);
const amountColumn = { ...monetaryColumns[0]!, currencyLabel: 'CNY' };
assert.equal(one2manyColumnDisplayValue(amountColumn, 1234.5), '¥1,234.50');
assert.equal(one2manyColumnDisplayValue(amountColumn, 0), '¥0.00');
assert.equal(one2manyColumnDisplayValue(amountColumn, -1234.5), '-¥1,234.50');
assert.equal(one2manyColumnDisplayValue(amountColumn, null), '');
assert.equal(one2manyColumnInputValue(amountColumn, 1234.5), '1234.50');
assert.equal(one2manyColumnInputValue(amountColumn, null), '');
const monetaryDraft = createOne2manyDraftRow({
  key: 'draft-money',
  primary: 'amount',
  columns: monetaryColumns,
  defaults: { amount: 1, currency_id: [1, 'CNY'] },
});
assert.deepEqual(monetaryDraft.values.currency_id, [1, 'CNY']);
assert.deepEqual(monetaryDraft.dirtyFields, ['amount'], 'currency dependency remains readable without becoming a write field');
const monetaryHydratedRow = {
  key: 'id:9', id: 9, isNew: false, removed: false, dirty: false, dirtyFields: [],
  values: { id: 9, amount: '', currency_id: '' },
};
mergeOne2manyHydratedRecords({
  rows: [monetaryHydratedRow],
  columns: monetaryColumns,
  records: [{ id: 9, amount: 12.5, currency_id: [1, 'CNY'] }],
});
assert.deepEqual(monetaryHydratedRow.values.currency_id, [1, 'CNY']);
assert.equal(
  one2manyColumnDisplayValue({
    name: 'business_date',
    label: '日期',
    ttype: 'date',
    required: false,
    temporal: { kind: 'date', timezoneAuthority: 'not_applicable' },
  }, '2025-06-10T09:00:00'),
  '2025-06-10',
);
assert.equal(
  one2manyColumnDisplayValue({
    name: 'business_time',
    label: '时间',
    ttype: 'datetime',
    required: false,
    temporal: { kind: 'datetime', timezoneAuthority: 'user' },
  }, '2025-06-10T09:00:30', 'UTC'),
  '2025-06-10 09:00',
);
assert.equal(
  one2manyColumnDisplayValue({
    name: 'duration',
    label: '工时',
    ttype: 'float',
    widget: 'float_time',
    required: false,
    digits: [16, 3],
    unit: { kind: 'duration', code: 'hour', label: '小时' },
  }, 1.5),
  '1.500 小时',
);
assert.equal(
  one2manyColumnInputValue({ name: 'duration', label: '工时', ttype: 'float', widget: 'float_time', required: false }, 1.5),
  1.5,
);
const integerColumn = { name: 'count', label: '数量', ttype: 'integer', required: false };
assert.equal(one2manyColumnDisplayValue(integerColumn, 2.7), '3');
assert.equal(one2manyColumnDisplayValue(integerColumn, -2.7), '-3');
assert.equal(one2manyColumnDisplayValue(integerColumn, null), '');
assert.equal(one2manyColumnDisplayValue(integerColumn, false), '');
assert.equal(one2manyColumnDisplayValue({ name: 'active', label: '启用', ttype: 'boolean', required: false }, true), '是');
assert.equal(one2manyColumnDisplayValue({ name: 'active', label: '启用', ttype: 'boolean', required: false }, false), '否');
assert.equal(
  one2manyColumnDisplayValue({
    name: 'opened_at',
    label: '开启时间',
    ttype: 'datetime',
    required: false,
    temporal: { kind: 'datetime', timezoneAuthority: 'user' },
  }, '2025-06-10T09:00:00', 'UTC'),
  '2025-06-10 09:00',
);
assert.equal(isOne2manyEmptyValue({ name: 'active', label: '启用', ttype: 'boolean', required: false }, false), false, 'false is a readable business fact');
const dynamicColumn = {
  name: 'note', label: '说明', ttype: 'char', required: false,
  modifiers: {
    invisible: { kind: 'field_compare', field: 'state', operator: '=', value: 'hidden' },
    readonly: { kind: 'field_compare', field: 'state', operator: '=', value: 'done' },
    required: { kind: 'field_compare', field: 'state', operator: '=', value: 'draft' },
  },
};
assert.deepEqual(resolveOne2manyRowColumnBehavior(dynamicColumn, { state: 'draft', note: '' }), {
  invisible: false, columnInvisible: false, readonly: false, required: true,
});
assert.deepEqual(resolveOne2manyRowColumnBehavior(dynamicColumn, { state: 'done', note: 'locked' }), {
  invisible: false, columnInvisible: false, readonly: true, required: false,
});
assert.deepEqual(resolveOne2manyRowColumnBehavior(dynamicColumn, { state: 'hidden', note: '' }), {
  invisible: true, columnInvisible: false, readonly: false, required: false,
});
const immutableExistingRelationColumn = {
  name: 'project_id', label: '项目', ttype: 'many2one', required: true,
  readonly: false,
  modifiers: { readonly: { kind: 'field_truthy', field: 'id' } },
};
assert.equal(
  resolveOne2manyRowColumnBehavior(immutableExistingRelationColumn, { id: 33, project_id: [427, '项目'] }).readonly,
  true,
  'an existing relation row must consume its dynamic readonly modifier',
);
assert.equal(
  resolveOne2manyRowColumnBehavior(immutableExistingRelationColumn, { id: false, project_id: false }).readonly,
  false,
  'a new relation row must remain editable when the dynamic readonly modifier is false',
);
assert.throws(() => resolveOne2manyRowColumnBehavior({
  ...dynamicColumn, modifiers: { column_invisible: "context.get('hide_note')" },
}, {}, {}));
assert.equal(resolveOne2manyRowColumnBehavior({
  ...dynamicColumn,
  modifiers: { column_invisible: { kind: 'field_truthy', field: 'parent.hide_note' } },
}, {}, { hide_note: false }).columnInvisible, false);
assert.equal(resolveOne2manyRowColumnBehavior({
  ...dynamicColumn,
  modifiers: {
    invisible: {
      kind: 'field_compare', field: 'parent.contract_source_kind', operator: '!=', value: 'general_contract',
    },
  },
}, {}, { contract_source_kind: 'contract' }).invisible, true);
assert.equal(resolveOne2manyRowColumnBehavior({
  ...dynamicColumn,
  modifiers: {
    invisible: {
      kind: 'field_compare', field: 'parent.contract_source_kind', operator: '!=', value: 'general_contract',
    },
  },
}, {}, { contract_source_kind: 'general_contract' }).invisible, false,
'a parent-field change must immediately reverse the same column modifier without rebuilding its descriptor');
const hiddenRequiredColumn = {
  ...dynamicColumn,
  required: true,
  modifiers: { column_invisible: true },
};
const hiddenRows = { line_ids: [{
  key: 'hidden-column', id: 10, isNew: false, removed: false, dirty: false, dirtyFields: [],
  values: { state: 'draft', note: '' },
}] };
assert.equal(setOne2manyDraftRowField({
  rowsByField: hiddenRows, fieldName: 'line_ids', rowKey: 'hidden-column', column: hiddenRequiredColumn, value: 'mutated',
}), false);
assert.equal(hiddenRows.line_ids[0].dirty, false);
assert.deepEqual(collectOne2manyDraftValidationFromRows({
  rowsByField: hiddenRows, model: 'x.parent', recordId: 1, resolvePrimaryColumn: () => 'state', resolveColumns: () => [hiddenRequiredColumn],
}), { issues: [], rowErrors: {}, cellErrors: {} });
const dynamicRows = { line_ids: [{
  key: 'done', id: 7, isNew: false, removed: false, dirty: false, dirtyFields: [],
  values: { state: 'done', note: 'locked' },
}, {
  key: 'draft', id: 8, isNew: false, removed: false, dirty: true, dirtyFields: [],
  values: { state: 'draft', note: '' },
}, {
  key: 'hidden', id: 9, isNew: false, removed: false, dirty: true, dirtyFields: [],
  values: { state: 'hidden', note: '' },
}] };
assert.equal(setOne2manyDraftRowField({
  rowsByField: dynamicRows, fieldName: 'line_ids', rowKey: 'done', column: dynamicColumn, value: 'mutated',
}), false);
assert.equal(dynamicRows.line_ids[0].values.note, 'locked');
assert.equal(dynamicRows.line_ids[0].dirty, false);
dynamicRows.line_ids[1].modifierPatches = { note: { invisible: true, required: true } };
assert.deepEqual(collectOne2manyDraftValidationFromRows({
  rowsByField: dynamicRows, model: 'x.parent', recordId: 1, resolvePrimaryColumn: () => 'state', resolveColumns: () => [dynamicColumn],
}), {
  issues: [],
  rowErrors: {},
  cellErrors: {},
});
const requiredRows = { line_ids: [{
  key: 'new-required', id: 0, isNew: true, removed: false, dirty: true, dirtyFields: [],
  values: { partner_id: false },
}] };
{
  const structured = collectOne2manyDraftValidationFromRows({
    rowsByField: requiredRows,
    model: 'x.parent',
    recordId: null,
    resolvePrimaryColumn: () => 'partner_id',
    resolveColumns: () => [{ ...many2oneColumn, required: true }],
  });
  assert.deepEqual(structured.issues, ['line_ids 第1行往来单位不能为空']);
  assert.deepEqual(structured.rowErrors, { 'line_ids:new-required': ['往来单位不能为空'] });
  assert.deepEqual(Object.keys(structured.cellErrors), ['line_ids:new-required:partner_id']);
  // The cell error states its business ownership: parent model and draft, the
  // relation that owns the row, the stable draft row key and the cell code.
  assert.deepEqual(structured.cellErrors['line_ids:new-required:partner_id'], {
    code: 'REQUIRED_VALUE_MISSING',
    message: '往来单位不能为空',
    target: {
      model: 'x.parent',
      recordId: null,
      fieldCode: 'line_ids',
      row: {
        relationField: 'line_ids',
        recordId: null,
        rowKey: 'new-required',
        cellField: 'partner_id',
      },
    },
  });
}
const inlineActions = one2manyRowActionsFromSubview({ tree: { row_actions: [
  {
    label: 'Open Child', kind: 'object', payload: { method: 'action_open', type: 'object' },
    native_identity: { authoritative: true, canonical_region: 'row_actions', native_locator: '/form/field[1]/tree[1]/button[1]' },
    action_safety: { classification: 'safe', requires_confirm: false },
  },
  {
    label: 'Context Child', kind: 'object', payload: { method: 'action_context', type: 'object', context_raw: "{'default_mode': 'edit'}" },
    native_identity: { authoritative: true, canonical_region: 'row_actions', native_locator: '/form/field[1]/tree[1]/button[2]' },
    action_safety: { classification: 'safe', requires_confirm: false },
  },
  {
    label: 'Conditional Child', kind: 'object', payload: { method: 'action_conditional', type: 'object' },
    native_identity: { authoritative: true, canonical_region: 'row_actions', native_locator: '/form/field[1]/tree[1]/button[3]' },
    action_safety: { classification: 'safe', requires_confirm: false },
    visible: { attrs: { invisible: { kind: 'field_truthy', field: 'blocked' } }, domain: [], states: [] },
  },
  { label: 'Synthetic', kind: 'open', payload: { view_mode: 'form' } },
] } });
assert.deepEqual(inlineActions.map((action) => ({ label: action.label, enabled: action.enabled })), [
  { label: 'Open Child', enabled: true },
  { label: 'Context Child', enabled: false },
  { label: 'Conditional Child', enabled: false },
]);
assert.deepEqual(resolveLoadKanbanFieldApplyState({
  kanbanContractFields: [{ name: 'name' }, { name: 'lifecycle_state' }] as unknown as string[],
  fallbackKanbanFields: [], advancedContractFields: [], uniqueFieldsFn: (fields) => [...new Set(fields)],
  kanbanProfile: { titleField: 'name', primaryFields: [], secondaryFields: [], statusFields: [], metricFields: [], quickActionCount: 0 },
}).kanbanFields, ['name', 'lifecycle_state']);

// table_card_record_set_equivalent
const rows = [{ id: 1, name: 'A' }, { id: 2, name: 'B' }];
assert.deepEqual(groupCollectionRecords(rows, '')[0].records.map((row) => row.id), [1, 2]);

// query_context_preserved_across_switch
const switched = buildCollectionRouteQuery({ search: 'alpha', group_by: 'state', order: 'name asc', list_offset: '20' }, { viewMode: 'kanban', listOffset: 20 });
assert.deepEqual(switched, { search: 'alpha', group_by: 'state', order: 'name asc', list_offset: '20', view_mode: 'kanban' });

// card_opens_same_detail_form
const detailFromTable = buildActionViewRowClickTarget({ sceneKey: 'records.list', targetModel: 'x.model', rawId: 7, menuId: 3, actionId: 4, carryQuery: { view_mode: 'tree' } });
const detailFromCard = buildActionViewRowClickTarget({ sceneKey: 'records.list', targetModel: 'x.model', rawId: 7, menuId: 3, actionId: 4, carryQuery: { view_mode: 'kanban' } });
const editableDetail = buildActionViewRowClickTarget({ sceneKey: 'records.list', targetModel: 'x.model', rawId: 7, menuId: 3, actionId: 4, carryQuery: {}, editable: true });
assert.equal(detailFromTable?.name, detailFromCard?.name);
assert.equal(detailFromTable?.params.sceneKey, detailFromCard?.params.sceneKey);
assert.equal(editableDetail?.name, 'page');
assert.equal(editableDetail?.params.sceneKey, 'records.list');
assert.equal(editableDetail?.query.record_id, '7');
assert.equal(editableDetail?.query.render_profile, 'edit');
assert.equal(resolveCollectionWriteAuthority({ modelRights: undefined }), false);
assert.equal(resolveCollectionWriteAuthority({ modelRights: { write: undefined } }), false);
assert.equal(resolveCollectionWriteAuthority({ modelRights: { write: false } }), false);
assert.equal(resolveCollectionWriteAuthority({ modelRights: { write: true } }), true);
assert.equal(shouldUseCanonicalCollectionDetail({ viewMode: 'kanban', collectionSemantic: 'card' }), true);
assert.equal(shouldUseCanonicalCollectionDetail({ viewMode: 'kanban', collectionSemantic: 'workflow_board' }), false);

// detail_back_restores_collection_context
assert.deepEqual(pickContractNavQuery(switched), switched);
const completeGroupedContext = {
  ...switched,
  group_sample_limit: '10', group_sort: 'asc', group_collapsed: 'draft', group_page: 'draft:20',
  group_offset: '40', group_fp: 'fingerprint', group_wid: 'window', group_wdg: 'digest', group_wik: 'identity',
};
assert.deepEqual(pickContractNavQuery(completeGroupedContext), completeGroupedContext);
assert.equal(collectionContextStorageKey('anchor', 4, 3), 'sc:collection-anchor:4:3');
assert.equal(resolveCollectionAnchorId({ id: 27 }), '27');
assert.equal(resolveCollectionAnchorId({ id: 0 }), '');

// responsive_auto_card_distinct_from_explicit_card
assert.equal(resolveResponsiveCollectionPresentation({ explicitMode: 'table', compactViewport: true }), 'responsive_table_card');
assert.equal(resolveResponsiveCollectionPresentation({ explicitMode: 'card', compactViewport: true }), 'explicit_card');

// unknown_kanban_semantic_fails_safe
assert.equal(resolveActionCollectionPresentation(
  normalizedCollectionContract('kanban', { semantic: 'mystery' }),
  'kanban',
).semantic, 'card');

// Native desktop tree columns within the product budget remain authoritative;
// narrow widths use horizontal scrolling instead of silently hiding fields.
const twelveNativeColumns = Array.from({ length: 12 }, (_, index) => ({ field: `field_${index + 1}`, width: 160 }));
assert.deepEqual(resolveDesktopListCandidates({
  fields: twelveNativeColumns,
  availableWidth: 900,
  capacity: 12,
}), twelveNativeColumns.map((item) => item.field));
assert.equal(resolveDesktopListCandidates({
  fields: [...twelveNativeColumns, { field: 'field_13', width: 160 }],
  availableWidth: 900,
  capacity: 12,
}).length <= 12, true);

// empty_state_copy_follows_the_entry_capability: the empty surface and the
// create entry describe one capability, so a surface the user can create on
// must not present the read-only copy the account-without-the-right case uses.
assert.equal(resolveCollectionEmptyStateKind({ hasActiveConditions: false, canCreateRecord: true }), 'create');
assert.equal(resolveCollectionEmptyStateKind({ hasActiveConditions: false, canCreateRecord: false }), 'readonly');
// an active condition query explains the empty result before the capability does
assert.equal(resolveCollectionEmptyStateKind({ hasActiveConditions: true, canCreateRecord: true }), 'filtered');
assert.equal(resolveCollectionEmptyStateKind({ hasActiveConditions: true, canCreateRecord: false }), 'filtered');
assert.notEqual(
  resolveCollectionEmptyStateKind({ hasActiveConditions: false, canCreateRecord: true }),
  resolveCollectionEmptyStateKind({ hasActiveConditions: false, canCreateRecord: false }),
  'the empty copy must differ between a surface that can create and one that cannot',
);

// Row identity, not a display value, decides whether two collection rows are
// the same business row. The first business column is frequently a constant
// (a payment request's imported lines all read 来源类型=结算单明细), so keying
// the duplicate rule on it rejected legitimate collections and produced a
// false "存在重复行值" block with zero write requests.
const constantFirstColumn = { name: 'source_line_type', label: '来源类型', ttype: 'char', required: false };
const constantFirstValueRows = { outflow_line_ids: [
  {
    key: 'row-a', id: 501, isNew: false, removed: false, dirty: false, dirtyFields: [],
    values: { source_line_type: '结算单明细' },
  },
  {
    key: 'row-b', id: 502, isNew: false, removed: false, dirty: true, dirtyFields: [],
    values: { source_line_type: '结算单明细' },
  },
] };
assert.deepEqual(
  collectOne2manyDraftValidationFromRows({
    rowsByField: constantFirstValueRows,
    model: 'payment.request',
    recordId: 1813,
    resolvePrimaryColumn: () => 'source_line_type',
    resolveColumns: () => [constantFirstColumn],
  }),
  { issues: [], rowErrors: {}, cellErrors: {} },
  'two persisted rows that share a display value are two different rows, so an edited collection must not be blocked as duplicate',
);
// The same applies to unsaved draft rows: two new lines that happen to share a
// value are still two lines.
const twoDraftRowsSameValue = { outflow_line_ids: [
  { key: 'draft-1', id: 0, isNew: true, removed: false, dirty: true, dirtyFields: [], values: { source_line_type: '结算单明细' } },
  { key: 'draft-2', id: 0, isNew: true, removed: false, dirty: true, dirtyFields: [], values: { source_line_type: '结算单明细' } },
] };
assert.deepEqual(
  collectOne2manyDraftValidationFromRows({
    rowsByField: twoDraftRowsSameValue,
    model: 'payment.request',
    recordId: 1813,
    resolvePrimaryColumn: () => 'source_line_type',
    resolveColumns: () => [constantFirstColumn],
  }),
  { issues: [], rowErrors: {}, cellErrors: {} },
  'unsaved rows are identified by their draft row key, not by a shared column value',
);
// The invariant the adapter does own is kept: the same row identity must not be
// collected twice, and that is still reported.
const repeatedIdentityRows = { outflow_line_ids: [
  { key: 'row-a', id: 501, isNew: false, removed: false, dirty: true, dirtyFields: [], values: { source_line_type: '结算单明细' } },
  { key: 'row-a', id: 501, isNew: false, removed: false, dirty: true, dirtyFields: [], values: { source_line_type: '结算单明细' } },
] };
const repeatedIdentity = collectOne2manyDraftValidationFromRows({
  rowsByField: repeatedIdentityRows,
  model: 'payment.request',
  recordId: 1813,
  resolvePrimaryColumn: () => 'source_line_type',
  resolveColumns: () => [constantFirstColumn],
});
assert.deepEqual(repeatedIdentity.issues, ['outflow_line_ids 存在重复明细行：结算单明细']);
assert.deepEqual(repeatedIdentity.rowErrors, { 'outflow_line_ids:row-a': ['明细行重复：结算单明细'] });
assert.deepEqual(Object.keys(repeatedIdentity.cellErrors), []);
assert.equal(one2manyRowCollectionIdentity({ key: 'x', id: 9 } as never), 'id:9');
assert.equal(one2manyRowCollectionIdentity({ key: 'x', id: 0 } as never), 'key:x');
assert.equal(one2manyRowCollectionIdentity({ key: '', id: 0 } as never), '',
  'a row with neither a record id nor a draft key has no identity and is never compared');

console.log('[collection-view-semantics] PASS');

// Real normalized carrier order: collection declaration precedes native descriptor discovery.
const orderedKanban = normalizedCollectionContract('kanban', {}, ['date', 'state', 'name', 'strategy']);
orderedKanban.snapshot.layoutContract.listProfile = {columns: ['name', 'strategy', 'state']};
assert.deepEqual(extractKanbanFieldsFromContract(orderedKanban), ['name', 'strategy', 'state', 'date']);
orderedKanban.snapshot.layoutContract.listProfile = {columns: ['private_field', 'name']};
assert.deepEqual(extractKanbanFieldsFromContract(orderedKanban), ['name', 'date', 'state', 'strategy']);
console.log('kanban published ordering: 2 assertions PASS');

const contextColumn = { ...dynamicColumn, modifiers: { column_invisible: {
  kind: 'value_truthy', semantics: 'python', value_expr: { kind: 'context_get', key: 'view_no_maturity', default: false },
} } };
assert.equal(resolveOne2manyRowColumnBehavior(contextColumn, {}, { '$native.context': { view_no_maturity: true } }).columnInvisible, true);
assert.equal(resolveOne2manyRowColumnBehavior(contextColumn, { '$native.context': { view_no_maturity: true } }, { '$native.context': {} }).columnInvisible, false);
assert.throws(() => resolveOne2manyRowColumnBehavior(contextColumn, { '$native.context': {} }, {}));
assert.throws(() => resolveOne2manyRowColumnBehavior({ ...dynamicColumn, modifiers: {
  readonly: { kind: 'field_truthy', field: 'parent.missing' },
} }, { 'parent.missing': false }, {}));
console.log('one2many context namespace and missing-parent denial: passed');

const relationColumns = [
  { name: 'partner_id', label: 'Partner', ttype: 'many2one' },
  { name: 'other_id', label: 'Other', ttype: 'many2one' },
  { name: 'tag_ids', label: 'Tags', ttype: 'many2many' },
];
const relationBehavior = (node: unknown, values: Record<string, unknown>) => resolveOne2manyRowColumnBehavior(
  { name: 'note', label: 'Note', modifiers: { readonly: node } }, values, {}, {}, relationColumns,
).readonly;
const equalPartner = { kind: 'field_compare', semantics: 'python', field: 'partner_id', operator: '==', value: 7 };
assert.equal(relationBehavior(equalPartner, { partner_id: [7, 'Display'] }), true);
assert.equal(relationBehavior(equalPartner, { partner_id: [8, 'Display'] }), false);
assert.equal(relationBehavior(equalPartner, { partner_id: 7 }), true);
assert.equal(relationBehavior(equalPartner, { partner_id: false }), false);
assert.equal(relationBehavior({ ...equalPartner, value_field: 'other_id' }, { partner_id: [7, 'A'], other_id: [7, 'B'] }), true);
assert.equal(relationBehavior({ kind: 'not', expr: { kind: 'any', exprs: [equalPartner] } }, { partner_id: [7, 'A'] }), false);
assert.equal(relationBehavior({ kind: 'value_compare', semantics: 'python', operator: '==',
  left: { kind: 'field_value', field: 'partner_id' }, right: { kind: 'literal', value: 7 },
}, { partner_id: [7, 'A'] }), true);
assert.equal(relationBehavior({ ...equalPartner, field: 'tag_ids', value: [7, 8] }, { tag_ids: [7, 8] }), true);
assert.equal(relationBehavior({ ...equalPartner, field: 'tag_ids', value: [7, 8] }, { tag_ids: [8, 7] }), false);
assert.equal(relationBehavior({ kind: 'field_truthy', field: 'tag_ids' }, { tag_ids: [] }), false);
for (const malformed of [null, true, 0, -1, 1.5, '7', [], [7], [7, 8], [7, 'A', 9]]) {
  assert.throws(() => relationBehavior(equalPartner, { partner_id: malformed }), { name: 'ContractGapError' });
}
assert.throws(() => relationBehavior({ kind: 'field_truthy', field: 'tag_ids' }, { tag_ids: [[6, 0, [7]]] }), { name: 'ContractGapError' });
// Legacy domain nodes retain their previous comparator, including display-pair handling.
assert.equal(relationBehavior({ ...equalPartner, semantics: undefined }, { partner_id: [7, 'A'] }), true);
console.log('typed child native relation operands: passed');
assert.equal(resolveOne2manyRowColumnBehavior({ name: 'note', label: 'Note', modifiers: { readonly: {
  kind: 'field_compare', semantics: 'python', field: 'parent.partner_id', operator: '==', value: 7,
} } }, { '$native.fieldTypes': { partner_id: 'char' } }, {
  partner_id: [7, 'Parent'], '$native.fieldTypes': { partner_id: 'many2one' },
}).readonly, true);

const initNativeRows = (source: unknown) => initOne2manyRowsFromRelationSource({ source, relationOptions: [],
  primary: 'name', columns: [{ name: 'name', label: 'Name', ttype: 'char' }] });
assert.equal(initNativeRows([[0, 0, { name: 'Default' }]])[0]?.values.name, 'Default');
assert.deepEqual(initNativeRows([[6, 0, [5]], [4, 7], [0, 0, { name: 'New' }]]).map(row => row.id), [5, 7, null]);
for (const source of [[[1, 5, { name: 'Delta' }]], [[2, 5]], [[3, 5]], [[5, 0]],
  [[4, 5], [6, 0, [7]]], [[0, 0, []]], [[6, 0, ['5']]], [5, 5], [[4, 5], [4, 5]]]) {
  assert.throws(() => initNativeRows(source), { name: 'ContractGapError' });
}
console.log('native initial snapshot grammar and denial: passed');

assert.throws(() => initNativeRows([[0, 0, { name: 'Known', account_id: 7 }]]), { name: 'ContractGapError' });
assert.throws(() => initNativeRows([[0, 0, { name: 'Known', id: 7 }]]), { name: 'ContractGapError' });

const forcedColumns = one2manyColumnsFromSubview({ tree: {
  columns: ['hidden_value'], column_occurrences: [{ name: 'hidden_value', field_type: 'char',
    attributes: { force_save: '1' }, modifiers: { invisible: true, readonly: true } }],
} }, () => null);
assert.equal(forcedColumns[0]!.forceSave, true);
assert.equal(forcedColumns[0]!.readonly, true);
assert.equal(forcedColumns[0]!.modifiers?.invisible, true);
assert.throws(() => one2manyColumnsFromSubview({ tree: {
  columns: ['hidden_value'], column_occurrences: [{ name: 'hidden_value', attributes: { force_save: 'maybe' } }],
} }, () => null), { name: 'ContractGapError' });
console.log('native hidden force_save declaration and invalid rejection: passed');

// Native JSON cells share the declared readable-value path with root fields.
const jsonColumn = { name: 'structured_value', label: '结构化值', ttype: 'json', required: false };
for (const empty of [null, undefined, false, {}, []]) assert.equal(one2manyColumnDisplayValue(jsonColumn, empty), '');
assert.equal(one2manyColumnDisplayValue(jsonColumn, { amount: 100 }), '{"amount":100}');
assert.equal(one2manyColumnDisplayValue(jsonColumn, [{ amount: 100 }]), '[{"amount":100}]');
assert.equal(one2manyColumnDisplayValue(jsonColumn, { zh_CN: '原始结构值' }), '{"zh_CN":"原始结构值"}', 'JSON must not be mistaken for a translated label');


const { weightedRelationDisplay } = await import('../src/components/template/weightedRelationDisplay');
const weightedSpec = { kind: 'weighted_relation', version: 1, relation_model: 'x.authorized.account',
  label_field: 'display_name', key_encoding: 'csv_ids', value_unit: '%', mode: 'readonly', empty_text: '未分配' };
const weightedContext = { allowed_company_ids: [8] };
const weightedRaw = { '11,12': 75.5, '13': 0 };
let weightedReads = 0;
const weightedRead = async (params: { model: string; ids: number[]; fields: string[]; context: Record<string, unknown> }) => {
  weightedReads++;
  assert.equal(params.model, 'x.authorized.account');
  assert.deepEqual(params.context, weightedContext);
  assert.deepEqual(params.fields, ['id', 'display_name']);
  return { records: params.ids.map(id => ({ id, display_name: `账户${id}` })) };
};
assert.equal(await weightedRelationDisplay(weightedSpec, weightedRaw, weightedContext, weightedRead), '账户13：0%；账户11 / 账户12：75.5%');
assert.deepEqual(weightedRaw, { '11,12': 75.5, '13': 0 }, 'display never mutates native values');
for (const empty of [false, null, {}]) assert.equal(await weightedRelationDisplay(weightedSpec, empty, weightedContext, weightedRead), '未分配');
assert.equal(weightedReads, 1);
for (const invalid of [{ '0': 100 }, { '11,11': 100 }, { '11': '100' }, { '11': Infinity }, { '1e3': 100 }, []]) {
  await assert.rejects(weightedRelationDisplay(weightedSpec, invalid, weightedContext, weightedRead), { name: 'ContractGapError' });
}
await assert.rejects(weightedRelationDisplay(undefined, {}, weightedContext, weightedRead), { name: 'ContractGapError' });
await assert.rejects(weightedRelationDisplay({ ...weightedSpec, mode: 'edit' }, {}, weightedContext, weightedRead), { name: 'ContractGapError' });
await assert.rejects(weightedRelationDisplay(weightedSpec, { '11': 100 }, undefined, weightedRead), { name: 'ContractGapError' });
await assert.rejects(weightedRelationDisplay(weightedSpec, { '11': 100 }, weightedContext, async () => ({ records: [] })), { name: 'ContractGapError' });
await assert.rejects(weightedRelationDisplay(weightedSpec, { '11': 100 }, weightedContext, async () => { throw new Error('permission denied'); }), /permission denied/);
await assert.rejects(weightedRelationDisplay(weightedSpec, { '11': 100 }, weightedContext, async () => ({ records: [{ id: 12, display_name: 'Foreign' }] })), { name: 'ContractGapError' });
const weightedColumns = one2manyColumnsFromSubview({ tree: { columns: [{ name: 'distribution', type: 'json', widget: 'analytic_distribution', widget_semantics: weightedSpec }] } }, () => ({ type: 'json' }));
assert.deepEqual(weightedColumns[0].widgetSemantics, weightedSpec);
assert.equal(weightedColumns[0].widget, 'analytic_distribution');
console.log('[weighted-relation-display] PASS names, combined keys, zero, empty, invalid, denied, context, preservation');

const weightedOccurrences = one2manyColumnsFromSubview({ tree: {
  columns: [{ name: 'distribution', type: 'json', widget: 'analytic_distribution', widget_semantics: weightedSpec }],
  column_occurrences: [
    { name: 'distribution', field_type: 'json', widget: 'analytic_distribution', widget_semantics: weightedSpec, native_locator: '/tree/field[1]' },
    { name: 'distribution', field_type: 'json', widget: 'json', native_locator: '/tree/field[2]' },
    { name: 'distribution', field_type: 'json', widget: 'analytic_distribution', native_locator: '/tree/field[3]' },
  ],
} }, () => ({ type: 'json' }));
assert.deepEqual(weightedOccurrences[0].widgetSemantics, weightedSpec);
assert.equal(weightedOccurrences[1].widget, 'json');
assert.equal(weightedOccurrences[1].widgetSemantics, undefined, 'other occurrence never inherits weighted semantics');
assert.equal(weightedOccurrences[2].widgetSemantics, undefined, 'missing own semantics cannot borrow from business column');
await assert.rejects(weightedRelationDisplay(weightedOccurrences[2].widgetSemantics, {}, weightedContext, weightedRead), { name: 'ContractGapError' });

// Missing child dependencies are not native empty values, including existing rows.
for (const node of [
  { kind: 'field_truthy', field: 'missing_gate' },
  { kind: 'value_compare', semantics: 'python', operator: '==',
    left: { kind: 'field_value', field: 'missing_gate' }, right: { kind: 'literal', value: false } },
]) assert.throws(() => relationBehavior(node, {}), { name: 'ContractGapError' });
for (const field of ['partner_id','tag_ids']) {
  assert.throws(() => relationBehavior({kind:'field_truthy',field}, {id:33}), {name:'ContractGapError'});
  assert.throws(() => resolveOne2manyRowColumnBehavior({name:'note',label:'Note',modifiers:{readonly:{kind:'field_truthy',field:`parent.${field}`}}},
    {}, {'$native.fieldTypes':{[field]:field==='partner_id'?'many2one':'many2many'}}), {name:'ContractGapError'});
}
console.log('missing child and typed parent dependencies: denied');

// Empty collections have no row: a cell dependency cannot decide header layout.
const emptyColumn = {name: 'amount', label: 'Amount', modifiers: {
  invisible: {kind: 'field_truthy', field: 'display_type'},
  readonly: {kind: 'field_truthy', field: 'unknown_row_lock'},
  required: {kind: 'field_truthy', field: 'unknown_row_required'},
  column_invisible: {kind: 'field_truthy', field: 'parent.hide_amount'},
}};
assert.equal(resolveOne2manyColumnInvisible(emptyColumn, {hide_amount: false}), false);
assert.equal(resolveOne2manyColumnInvisible(emptyColumn, {hide_amount: true}), true);
assert.throws(() => resolveOne2manyColumnInvisible(emptyColumn, {}));
assert.throws(() => resolveOne2manyColumnInvisible({...emptyColumn, modifiers: {column_invisible: {kind: 'field_truthy', field: 'display_type'}}}, {}));
assert.throws(() => resolveOne2manyRowColumnBehavior(emptyColumn, {}, {hide_amount: false}));

// Embedded fields belong to their host occurrence, not the comodel default form.
const embeddedActor = { type: 'many2one', relation: 'res.users', relationEntry: {
  model: 'res.users', can_read: true, can_create: false, can_open: true,
} };
const firstHost = { fields: { create_uid: embeddedActor } };
const secondHost = { fields: { create_uid: { ...embeddedActor,
  relationEntry: { ...embeddedActor.relationEntry, can_read: false, can_open: false },
} } };
assert.equal(requireEmbeddedFieldDescriptor(firstHost, 'create_uid'), embeddedActor);
assert.equal(requireEmbeddedFieldDescriptor(secondHost, 'create_uid').relationEntry?.can_read, false);
assert.throws(() => requireEmbeddedFieldDescriptor({ fields: {} }, 'create_uid'));
assert.throws(() => requireEmbeddedFieldDescriptor({ fields: { create_uid: { type: 'many2one', relation: 'res.users' } } }, 'create_uid'));

const repeatedEmbeddedColumns = one2manyColumnsFromSubview({ tree: { columns: ['create_uid'], column_occurrences: [
  { name: 'create_uid', field_type: 'many2one', native_locator: 'first',
    fieldDescriptor: embeddedActor },
  { name: 'create_uid', field_type: 'many2one', native_locator: 'second',
    fieldDescriptor: secondHost.fields.create_uid },
] } }, () => embeddedActor);
assert.equal(repeatedEmbeddedColumns.length, 2);
assert.equal(repeatedEmbeddedColumns[0].relationReadable, true);
assert.equal(repeatedEmbeddedColumns[1].relationReadable, false);
assert.equal(repeatedEmbeddedColumns[1].nativeFieldDescriptor, secondHost.fields.create_uid);
