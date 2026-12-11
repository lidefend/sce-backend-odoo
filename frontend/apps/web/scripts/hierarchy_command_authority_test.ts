import assert from 'node:assert/strict';
import {
  hierarchyCommandDisabledReason,
  readHierarchyCommands,
  resolveHierarchyCommandAction,
} from '../src/app/action_runtime/useHierarchyCommandRuntime';
import type { ContractActionButton } from '../src/app/action_runtime/useActionViewContractActionButtonRuntime';
import { applyActionViewV2ButtonStatus } from '../src/app/runtime/actionViewContractActionRuntime';

const layoutCommand = {
  key: 'move', label: 'Move', kind: 'object', method: 'action_move', placement: 'overflow',
  availability_field: 'can_move',
};
const [command] = readHierarchyCommands([{ ...layoutCommand, allowed: true, enabled: true }]);
assert.equal(command.placement, 'overflow');
assert.equal(readHierarchyCommands([{ ...layoutCommand, kind: 'action' }]).length, 0);
const rule: ContractActionButton = {
  key: 'move_record', label: 'Move record', kind: 'object', level: 'toolbar',
  actionId: null, contractActionId: 'action.move', sourceWidgetId: 'page.header',
  sourceChannel: 'native_tree_toolbar_action', executionScope: 'record',
  backendIdentity: 'native_button:object:action_move:/tree[1]/header[1]/button[1]:1',
  nativeButton: true, methodName: 'action_move', model: 'x.model',
  selection: 'single', target: '', url: '', domainRaw: '', visibleProfiles: [], context: {},
  authorityEnabled: true, enabled: false, hint: '请选择 1 条记录', refreshPolicy: { on_success: [], mode: 'none' },
};
const row = { id: 7, can_move: true };
const match = (rules: ContractActionButton[], model = 'x.model') =>
  resolveHierarchyCommandAction(command, rules, model);
assert.equal(match([rule]), rule);
assert.equal(match([rule], 'other.model'), undefined);
assert.equal(match([{ ...rule, methodName: 'other' }]), undefined);
assert.equal(match([{ ...rule, nativeButton: false }]), undefined);
assert.equal(match([{ ...rule, sourceChannel: 'native_form_header' }]), undefined);
assert.equal(match([rule, { ...rule, contractActionId: 'action.ambiguous' }]), undefined);
const [explicit] = readHierarchyCommands([{ ...layoutCommand, authority_action_id: 'action.move' }]);
assert.equal(resolveHierarchyCommandAction(explicit, [rule, { ...rule, contractActionId: 'action.other' }], 'x.model'), rule);
assert.equal(resolveHierarchyCommandAction(explicit, [{ ...rule, contractActionId: 'action.other' }], 'x.model'), undefined);
assert.equal(hierarchyCommandDisabledReason(command, match([]), row), '当前页面契约未提供此命令的执行规则');
assert.equal(hierarchyCommandDisabledReason(command, rule, row), '');
assert.equal(hierarchyCommandDisabledReason(command, rule, null), '请先选择记录');
assert.equal(hierarchyCommandDisabledReason(command, rule, { id: 7 }), '当前记录不允许此操作');
assert.equal(hierarchyCommandDisabledReason(command, { ...rule, executionScope: 'context' }, row), '当前页面契约未提供此命令的执行规则');
assert.equal(hierarchyCommandDisabledReason(command, { ...rule, refreshPolicy: undefined }, row), '当前页面契约未提供此命令的执行规则');
const denied = applyActionViewV2ButtonStatus({ ...rule }, {});
assert.equal(hierarchyCommandDisabledReason(command, denied ?? undefined, row), '当前契约未授予此操作');

console.log('[hierarchy_command_authority_test] PASS cases=17');
