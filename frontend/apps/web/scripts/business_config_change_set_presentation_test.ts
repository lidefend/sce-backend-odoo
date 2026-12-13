import assert from 'node:assert/strict';
import { resolveBusinessConfigChangeSetPresentation } from '../src/views/businessConfigSurface/changeSetPresentation';
import { resolveBusinessConfigChangeSetImpact } from '../src/views/businessConfigSurface/changeSetImpact';
import type { BusinessConfigChangeSet, BusinessConfigChangeSetState } from '../src/api/businessConfig';

function changeSet(state: BusinessConfigChangeSetState, itemCount: number, failureMessage = ''): BusinessConfigChangeSet {
  return {
    id: 1,
    token: 'test-token',
    state,
    name: 'test',
    user_id: 1,
    company_id: 1,
    role_key: '',
    database_name: 'test',
    expires_at: '',
    published_at: '',
    failure_message: failureMessage,
    item_count: itemCount,
    items: Array.from({ length: itemCount }, (_, index) => ({
      id: index + 1,
      config_type: 'form' as const,
      target_key: `target-${index}`,
      model: 'test.model',
      view_type: 'form',
      action_id: 1,
      view_id: 1,
      role_key: '',
      current_contract_id: 0,
      current_version: 0,
      current_payload_hash: '',
      diff_summary: {},
      reversible: true,
      risk_level: 'low' as const,
      validation_result: {},
      publish_result: {},
    })),
    publish_result: {},
  };
}

const loading = resolveBusinessConfigChangeSetPresentation(null, { loading: true });
assert.equal(loading.kind, 'loading');
assert.equal(loading.statusLabel, '读取中');

const empty = resolveBusinessConfigChangeSetPresentation(changeSet('draft', 0));
assert.equal(empty.kind, 'empty');
assert.equal(empty.title, '当前没有未发布修改');
assert.equal(empty.statusLabel, '无待发布修改');
assert.equal(empty.canDiscard, false);

const draft = resolveBusinessConfigChangeSetPresentation(changeSet('draft', 2));
assert.equal(draft.kind, 'draft');
assert.equal(draft.statusLabel, '有未发布修改');
assert.equal(draft.canPublish, true);

const publishing = resolveBusinessConfigChangeSetPresentation(changeSet('ready', 2), { publishing: true });
assert.equal(publishing.kind, 'draft');
assert.equal(publishing.statusLabel, '发布中');
assert.equal(publishing.canPublish, false);
assert.equal(publishing.canDiscard, false);

const failed = resolveBusinessConfigChangeSetPresentation(changeSet('failed', 1, '字段校验失败'));
assert.equal(failed.kind, 'failed');
assert.equal(failed.description, '字段校验失败');
assert.equal(failed.canPublish, false);
assert.equal(failed.canValidate, true);

const readFailure = resolveBusinessConfigChangeSetPresentation(null, { requestError: '读取失败' });
assert.equal(readFailure.kind, 'failed');
assert.equal(readFailure.canRetryLoad, true);

const published = resolveBusinessConfigChangeSetPresentation(changeSet('published', 2));
assert.equal(published.kind, 'published');
assert.equal(published.statusLabel, '已发布');
assert.equal(published.canRollback, true);
assert.equal(published.canDiscard, false);

const impactSet = changeSet('draft', 3);
impactSet.items[0] = {
  ...impactSet.items[0],
  config_type: 'form',
  model: 'project.project',
  action_id: 10,
  view_type: 'form',
  role_key: 'pm',
  risk_level: 'low',
};
impactSet.items[1] = {
  ...impactSet.items[1],
  config_type: 'list',
  model: 'project.project',
  action_id: 10,
  view_type: 'tree',
  role_key: 'pm',
  risk_level: 'medium',
};
impactSet.items[2] = {
  ...impactSet.items[2],
  config_type: 'menu',
  model: 'project.project',
  action_id: 10,
  view_type: 'menu',
  role_key: '',
  risk_level: 'high',
};
assert.deepEqual(resolveBusinessConfigChangeSetImpact(impactSet), {
  itemCount: 3,
  pageCount: 3,
  roleCount: 2,
  highRiskCount: 1,
  companyId: 1,
  pages: [
    'project.project · 入口 10 · form',
    'project.project · 入口 10 · tree',
    'project.project · 入口 10 · menu',
  ],
  roles: ['pm', '未限定角色'],
  configTypes: ['表单', '列表', '菜单'],
});
const duplicateImpact = changeSet('draft', 2);
duplicateImpact.items[1] = { ...duplicateImpact.items[1] };
assert.equal(resolveBusinessConfigChangeSetImpact(duplicateImpact)?.pageCount, 1);
assert.equal(resolveBusinessConfigChangeSetImpact(duplicateImpact)?.roleCount, 1);
assert.equal(resolveBusinessConfigChangeSetImpact(null), null);

console.log('[business_config_change_set_presentation_test] PASS cases=10');

import { effectiveConfigurationLabel, configurationTargetRoleLabel } from '../src/views/businessConfigSurface/effectiveConfiguration';
const effective = (rows: unknown[]) => ({ formStructureContract: { sourceAuthority: { governance_source: { businessConfigContracts: rows } } } });
assert.match(effectiveConfigurationLabel(effective([]), 'form'), /使用默认配置/);
assert.equal(effectiveConfigurationLabel(effective([{ id: 7, version_no: 2 }, { id: 8, version_no: 15 }]), 'form'), '表单新建态：配置 #7 · v2；配置 #8 · v15');
assert.match(effectiveConfigurationLabel({ snapshot_summary: { status_counts: { published: 258 } } }, 'form'), /尚未核验/);
assert.match(effectiveConfigurationLabel({ runtimeContract: { governance: { view_orchestration: { views: { tree: { business_config_contracts: [] } } } } } }, 'tree'), /使用默认配置/);
assert.match(effectiveConfigurationLabel(effective([{ id: 7, version_no: 2 }]), 'form', { '7': 'product_default' }), /使用默认配置；产品默认 #7 · v2/);
const legacy = effective([]);
Object.assign(legacy.formStructureContract.sourceAuthority.governance_source, { legacyFieldPolicyOverlay: true });
assert.match(effectiveConfigurationLabel(legacy, 'form'), /字段策略覆盖/);
console.log('[configuration_summary] PASS cases=6');

assert.equal(configurationTargetRoleLabel(undefined, 'admin', '管理员'), '未限定角色');
assert.equal(configurationTargetRoleLabel('  ', 'admin', '管理员'), '未限定角色');
assert.equal(configurationTargetRoleLabel('finance', 'admin', '管理员'), 'finance');
assert.equal(configurationTargetRoleLabel('admin', 'admin', '管理员'), '管理员');
assert.equal(configurationTargetRoleLabel('admin', 'admin', ''), 'admin');
console.log('[configuration_target_role] PASS cases=5');
