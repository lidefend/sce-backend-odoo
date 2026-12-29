import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import {
  prioritizeExplicitlyEnabledListColumns,
  resolveEnabledListColumns,
  resolveDesktopListCandidates,
  resolveResponsiveListColumns,
  listColumnVisibilityBlockReason,
} from '../../frontend/apps/web/src/pages/listPage/listColumnVisibility.ts';
import {
  deriveListColumnWidth,
  listColumnAdaptiveFloor,
  resolveListColumnBudgetWidth,
} from '../../frontend/apps/web/src/pages/listPage/listColumnWidth.ts';

const columns = [
  { name: 'name', defaultVisible: true },
  { name: 'company_type', defaultVisible: true },
  { name: 'sc_source_project_name', defaultVisible: false },
];

assert.equal(listColumnVisibilityBlockReason({ allow_visibility: false }, 'amount'), '当前页面的显示列已固定');
assert.equal(listColumnVisibilityBlockReason({ locked_columns: ['amount'] }, 'amount'), '此列由页面配置固定');
assert.equal(listColumnVisibilityBlockReason({ locked_columns: ['amount'] }, 'note'), '');
assert.equal(listColumnVisibilityBlockReason(undefined, 'name', 'name'), '至少保留一列');
assert.equal(listColumnVisibilityBlockReason(undefined, 'note', 'name'), '');

assert.deepEqual(
  resolveEnabledListColumns(columns, [], {}),
  ['name', 'company_type'],
  'optional=hide columns must not leak into the default desktop or mobile projection',
);

// A default-on optional column cannot evict a native field just because
// dates rank higher than text. User exclusions are applied before sizing.
const desktop = [
  {field:'title',width:190,nativeFixed:true},
  {field:'extra',width:110},
  {field:'time',width:140,nativeFixed:true},
  {field:'author',width:130,nativeFixed:true},
];
assert.deepEqual(resolveDesktopListCandidates({fields:desktop,availableWidth:340,capacity:3}), ['title','time','author']);
assert.deepEqual(resolveDesktopListCandidates({fields:desktop.slice(0,3),availableWidth:340,capacity:3}), ['title','extra','time']);
assert.equal(resolveDesktopListCandidates({fields:desktop.map(c=>({...c,nativeFixed:true})),availableWidth:340,capacity:3}).length,3);

const projectColumns = [
  'name', 'project_code', 'owner_id', 'operation_strategy', 'lifecycle_state', 'user_id', 'manager_id', 'contract_amount',
];
const projectDefaults = Object.fromEntries(projectColumns.map((name) => [name, name !== 'manager_id']));
const criticalColumns = ['name', 'project_code', 'lifecycle_state', 'user_id'];

const actionContractRuntimeSource = readFileSync(
  new URL('../../frontend/apps/web/src/app/action_runtime/useActionViewContractShapeRuntime.ts', import.meta.url),
  'utf8',
);
const listPageSource = readFileSync(new URL('../../frontend/apps/web/src/pages/ListPage.vue', import.meta.url), 'utf8');
const selectionExportSource = readFileSync(new URL('../../frontend/apps/web/src/app/runtime/actionViewSelectionExportRuntime.ts', import.meta.url), 'utf8');
assert.match(
  actionContractRuntimeSource,
  /cross_device_critical_columns:\s*crossDeviceCriticalColumns/,
  'the action contract shape runtime must explicitly preserve cross-device critical columns',
);
assert.match(listPageSource, /props\.selectionEnabled !== false/, 'selection must be a stable backend-governed list capability');
assert.match(selectionExportSource, /ids: options\.ids/, 'selected-record export must send only the explicit selected ids');
assert.match(selectionExportSource, /columnLabels:/, 'selected-record export must preserve governed business labels');

assert.equal(listColumnAdaptiveFloor('money'), 128, 'money columns must reserve enough width for business amounts and footer totals');
assert.equal(listColumnAdaptiveFloor('identity'), 168, 'business identifiers must retain a scannable desktop floor');
assert.equal(listColumnAdaptiveFloor('identity', true), 208, 'the primary identity floor must survive adaptive table distribution');
assert.equal(listColumnAdaptiveFloor('description'), 192, 'business names must retain a readable non-truncating floor');
assert.equal(listColumnAdaptiveFloor('relation'), 144, 'counterparty and relation labels must not collapse to token-sized columns');
assert.equal(
  deriveListColumnWidth({ label: '合同金额', type: 'monetary', role: 'money', values: [3665000] }),
  128,
  'derived money width must not shrink below the readable amount floor',
);
assert.equal(
  deriveListColumnWidth({ label: '项目名称', role: 'identity', primary: true, values: ['S69 支付台账演示项目'] }),
  208,
  'the authoritative row identity must receive a shared readable floor without model-specific width rules',
);
assert.equal(
  deriveListColumnWidth({ label: '项目名称', role: 'identity', values: ['S69 支付台账演示项目'] }),
  168,
  'non-primary identity columns retain the ordinary adaptive floor',
);
assert.equal(
  deriveListColumnWidth({ label: '单据状态', role: 'status' }),
  104,
  'status headers reserve both their text and the TDesign header controls on one line',
);
assert.equal(
  resolveListColumnBudgetWidth({ customWidth: 0, derivedWidth: 184, role: 'text' }),
  184,
  'responsive selection must budget the same content-derived width used by the rendered column',
);
assert.equal(
  resolveListColumnBudgetWidth({ customWidth: 112, derivedWidth: 184, role: 'text' }),
  112,
  'an explicit user column width must remain authoritative',
);

for (const client of ['windows-chromium', 'windows-edge', 'harmony-webview']) {
  const defaultDecision = resolveResponsiveListColumns({
    enabledColumns: projectColumns.filter((name) => projectDefaults[name]),
    orderedColumns: projectColumns,
    criticalColumns,
    defaultVisibility: projectDefaults,
    responsiveCandidates: ['name', 'project_code', 'lifecycle_state'],
    capacity: 3,
  });
  assert.equal(defaultDecision.visibleColumns.includes('user_id'), false, `${client}: lower-priority critical columns must respect responsive capacity`);
  assert.equal(defaultDecision.visibleColumns.includes('manager_id'), false, `${client}: default-hidden project manager must not leak`);
  assert.equal(defaultDecision.trace.find((row) => row.field === 'user_id')?.reasonCode, 'responsive_capacity');

  const restored = resolveResponsiveListColumns({
    enabledColumns: ['reference', 'actor', 'time'],
    orderedColumns: ['reference', 'actor', 'time'],
    responsiveCandidates: ['reference', 'time'],
    visibility: {actor: true}, capacity: 2,
  });
  assert.deepEqual(restored.visibleColumns, ['reference', 'actor', 'time']);
  assert.equal(restored.requiresOverflow, true);

  const managerEnabled = resolveResponsiveListColumns({
    enabledColumns: projectColumns,
    orderedColumns: projectColumns,
    criticalColumns,
    defaultVisibility: projectDefaults,
    visibility: { manager_id: true, owner_id: true, contract_amount: true, operation_strategy: true },
    responsiveCandidates: ['name', 'project_code', 'lifecycle_state'],
    capacity: 3,
  });
  assert.equal(managerEnabled.visibleColumns.includes('manager_id'), true, `${client}: explicit manager preference must survive responsive capacity`);
  assert.equal(managerEnabled.requiresOverflow, true, `${client}: explicit expansion must become controlled overflow when needed`);
  assert.equal(managerEnabled.trace.find((row) => row.field === 'manager_id')?.reasonCode, 'explicit_visible');

  const ownerHidden = resolveResponsiveListColumns({
    enabledColumns: projectColumns.filter((name) => name !== 'user_id' && name !== 'manager_id'),
    orderedColumns: projectColumns,
    criticalColumns,
    defaultVisibility: projectDefaults,
    visibility: { user_id: false },
    responsiveCandidates: ['name', 'project_code', 'lifecycle_state'],
    capacity: 3,
  });
  assert.equal(ownerHidden.visibleColumns.includes('user_id'), false, `${client}: explicit owner hide must remain authoritative`);
  assert.equal(ownerHidden.trace.find((row) => row.field === 'user_id')?.reasonCode, 'explicit_hidden');
}
assert.deepEqual(
  resolveEnabledListColumns(columns, [], { sc_source_project_name: true }),
  ['name', 'company_type', 'sc_source_project_name'],
  'column settings must still be able to opt in a default-hidden field',
);
assert.deepEqual(
  resolveEnabledListColumns(columns, [], { name: false, company_type: false, sc_source_project_name: true }),
  ['sc_source_project_name'],
  'explicit visibility preferences must remain authoritative',
);
assert.deepEqual(
  prioritizeExplicitlyEnabledListColumns(
    ['name', 'company_type', 'sc_source_project_name'],
    { name: true, company_type: true, sc_source_project_name: false },
    { sc_source_project_name: true },
  ),
  ['sc_source_project_name', 'name', 'company_type'],
  'an explicitly enabled default-hidden field must enter the adaptive desktop budget first',
);

console.log('[frontend_list_optional_columns_contract_test] PASS');
