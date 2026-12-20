/** Mount the real enterprise initialization panel with controlled transport. */
import assert from 'node:assert/strict';
import fs from 'node:fs';
import os from 'node:os';
import path from 'node:path';
import { pathToFileURL } from 'node:url';
import { createRequire } from 'node:module';
import { build } from 'esbuild';
import { parse, compileScript, registerTS } from 'vue/compiler-sfc';

const require = createRequire(import.meta.url);
registerTS(() => require('typescript'));
const root = process.cwd();
const temporary = fs.mkdtempSync(path.join(os.tmpdir(), 'enterprise-initialization-component-'));
const harnessEntry = path.join(temporary, 'harness.ts');
const output = path.join(temporary, 'harness.mjs');
fs.writeFileSync(harnessEntry, `
export { default as EnterpriseInitializationPanel } from ${JSON.stringify(
  path.join(root, 'frontend/apps/web/src/components/scene/EnterpriseReadinessPanel.vue'),
)};
export { default as EnabledEnterpriseScenes } from ${JSON.stringify(
  path.join(root, 'frontend/apps/web/src/components/product-shell/EnabledEnterpriseScenes.vue'),
)};
export { useSessionStore } from ${JSON.stringify(
  path.join(root, 'frontend/apps/web/src/stores/session.ts'),
)};
export { requireEnterpriseInitializationCatalog, requireEnterpriseInitializationDomain } from ${JSON.stringify(
  path.join(root, 'frontend/apps/web/src/composables/useEnterpriseReadiness.ts'),
)};
export { createApp, createRenderer, defineComponent, h, nextTick } from 'vue';
export { createPinia, setActivePinia } from 'pinia';
`);

const buttonStub = `
import { defineComponent, h } from 'vue';
export default defineComponent({
  name: 'ScButton', inheritAttrs: false, props: { disabled: Boolean }, emits: ['click'],
  setup(props, { attrs, emit, slots }) {
    return () => h('test-button', { ...attrs, disabled: props.disabled, onClick: () => { if (!props.disabled) emit('click'); } }, slots.default?.());
  },
});`;
const stateStub = `
import { defineComponent, h } from 'vue';
export default defineComponent({
  name: 'ScInlineState', inheritAttrs: false,
  setup(_, { attrs }) { return () => h('test-state', attrs, attrs.label); },
});`;

await build({
  entryPoints: [harnessEntry],
  bundle: true,
  platform: 'node',
  format: 'esm',
  target: 'node22',
  outfile: output,
  define: { 'import.meta.env': '{}' },
  alias: { vue: require.resolve('vue'), pinia: require.resolve('pinia') },
  plugins: [{
    name: 'enterprise-initialization-sfc',
    setup(builder) {
      builder.onLoad({ filter: /\.vue$/ }, (args) => {
        if (args.path.endsWith('/ScButton.vue')) {
          return { contents: buttonStub, loader: 'js', resolveDir: path.dirname(args.path) };
        }
        if (args.path.endsWith('/ScDisclosure.vue')) {
          return {
            contents: `import { h } from 'vue'; export default { props: ['title'],
              setup: (props, { slots }) => () => h('test-disclosure', [props.title, slots.default?.()]) };`,
            loader: 'js', resolveDir: path.dirname(args.path),
          };
        }
        if (args.path.endsWith('/ScInlineState.vue')) {
          return { contents: stateStub, loader: 'js', resolveDir: path.dirname(args.path) };
        }
        const { descriptor } = parse(fs.readFileSync(args.path, 'utf8'), { filename: args.path });
        return {
          contents: compileScript(descriptor, { id: args.path, inlineTemplate: true }).content,
          loader: 'ts',
          resolveDir: path.dirname(args.path),
        };
      });
    },
  }],
  logLevel: 'error',
});

const storage = () => {
  const values = new Map();
  return {
    getItem: key => values.has(key) ? values.get(key) : null,
    setItem: (key, value) => values.set(key, String(value)),
    removeItem: key => values.delete(key),
    clear: () => values.clear(),
  };
};
globalThis.sessionStorage = storage();
globalThis.localStorage = storage();
globalThis.window = {
  sessionStorage: globalThis.sessionStorage,
  localStorage: globalThis.localStorage,
  location: { pathname: '/', href: 'http://localhost/' },
  matchMedia: () => ({ matches: false, addEventListener() {}, removeEventListener() {} }),
};

const {
  EnterpriseInitializationPanel,
  EnabledEnterpriseScenes,
  useSessionStore,
  requireEnterpriseInitializationCatalog,
  requireEnterpriseInitializationDomain,
  createApp,
  createRenderer,
  defineComponent,
  h,
  nextTick,
  createPinia,
  setActivePinia,
} = await import(pathToFileURL(output));

const pending = [];
globalThis.fetch = ((_url, init) => new Promise((resolve, reject) => {
  pending.push({
    body: JSON.parse(String(init.body)),
    resolve: data => resolve(new Response(JSON.stringify({ ok: true, data, meta: {} }), {
      status: 200,
      headers: { 'content-type': 'application/json' },
    })),
    reject,
  });
}));

setActivePinia(createPinia());
const session = useSessionStore();
session.setToken('enterprise-initialization-component-token');
session.sessionDb = 'sc_dev_demo';
session.initStatus = 'ready';
session.recordContext = {
  company_id: 1,
  company_name: '示例企业',
  selected: null,
};

const companies = { id: 1, name: '示例企业' };
const catalogue = {
  contract_version: 'enterprise_initialization.v1',
  company: companies,
  domains: [
    ['D-01', 'enterprise.identity', '企业基本资料', 'foundation', '企业与组织', 10],
    ['D-02', 'organization.department', '组织部门', 'foundation', '企业与组织', 20],
    ['D-03', 'job.management', '岗位管理', 'foundation', '企业与组织', 30],
    ['D-04', 'personnel.management', '人员管理', 'people_access', '人员与权限', 40],
    ['D-05', 'enterprise.roles', '企业角色', 'people_access', '人员与权限', 50],
    ['D-06', 'approval.configuration', '审批配置', 'business_controls', '业务管控', 60],
    ['D-07', 'dictionary.management', '基础字典', 'business_foundation', '业务基础配置', 70],
    ['D-08', 'cost.management', '成本科目', 'business_foundation', '业务基础配置', 80],
    ['D-09', 'material.management', '物资管理', 'business_foundation', '业务基础配置', 90],
    ['D-10', 'finance.settings', '财务设置', 'professional_operations', '专业业务配置', 100],
    ['D-11', 'project.management', '项目管理', 'professional_operations', '专业业务配置', 110],
    ['D-12', 'scenario.entry', '场景入口', 'scenario_delivery', '场景与入口', 120],
  ].map(([domain_id, key, label, group_key, group_label, sequence]) => ({
    domain_id,
    key,
    label,
    group_key,
    group_label,
    sequence,
    read_intent: 'enterprise.initialization.domain.get',
  })),
  evaluated_at: '2026-12-17 00:00:00',
};
const organizationAction = {
  key: 'smart_construction_core.action_sc_organization_department',
  label: '配置组织架构',
  target: {
    type: 'action',
    action_xmlid: 'smart_construction_core.action_sc_organization_department',
    action_id: 42,
    model: 'hr.department',
    view_modes: ['tree'],
    scene_key: 'entry.smart_construction_core.action_sc_organization_department',
    entry_target: {
      type: 'scene',
      scene_key: 'entry.smart_construction_core.action_sc_organization_department',
      route: '/s/entry.smart_construction_core.action_sc_organization_department',
    },
  },
};
const systemParameterAction = {
  key: 'smart_construction_core.action_sc_product_system_parameter_v1',
  label: '系统参数',
  target: {
    type: 'action',
    action_xmlid: 'smart_construction_core.action_sc_product_system_parameter_v1',
    action_id: 52,
  },
};
const departmentDomain = {
  contract_version: 'enterprise_initialization.v1',
  company: companies,
  domain: catalogue.domains[1],
  status: 'misconfigured',
  status_label: '配置存在问题',
  summary: '当前公司的组织部门、层级和负责人归属。',
  facts: [{
    fact_id: 'department_structure',
    label: '部门层级与负责人归属',
    state: 'invalid',
    state_label: '配置存在问题',
    observed: { invalid_reference_count: 1 },
    observed_label: '已有 1 项部门归属异常需要处理。',
    requirement: '部门上级和负责人必须属于当前公司。',
    source_ref: 'hr.department.parent_id/manager_id',
    action_key: 'organization.department',
  }],
  issues: [{
    code: 'INITIALIZATION_FACT_INVALID',
    title: '部门负责人归属异常',
    severity: 'error',
    severity_label: '配置问题',
    blocking: false,
    message: '部门上级和负责人必须属于当前公司。',
    fact_id: 'department_structure',
    action_key: 'organization.department',
    actions: [organizationAction],
  }],
  actions: [organizationAction, systemParameterAction],
  evaluated_at: '2026-12-17 00:00:01',
};
const identityDomain = {
  contract_version: 'enterprise_initialization.v1',
  company: companies,
  domain: catalogue.domains[0],
  status: 'ready',
  status_label: '已具备办理条件',
  summary: '当前公司主体与必要业务参数。',
  facts: [{
    fact_id: 'payment_terms',
    label: '默认付款条件',
    state: 'satisfied',
    state_label: '已满足',
    observed: 'net30',
    observed_label: '账期 30 天',
    requirement: '默认付款条件已通过受控系统参数配置。',
    source_ref: 'res.company.sc_default_payment_terms',
    action_key: 'system.parameters',
  }],
  issues: [],
  actions: [systemParameterAction],
  evaluated_at: '2026-12-17 00:00:02',
};

requireEnterpriseInitializationCatalog(catalogue);
requireEnterpriseInitializationDomain(departmentDomain, 'D-02');
assert.throws(
  () => requireEnterpriseInitializationDomain(departmentDomain, 'D-04'),
  /企业初始化契约不完整/,
);
assert.throws(
  () => requireEnterpriseInitializationDomain({
    ...departmentDomain,
    status: 'forbidden',
    facts: departmentDomain.facts,
  }, 'D-02'),
  /企业初始化契约不完整/,
);
assert.throws(
  () => requireEnterpriseInitializationDomain({
    ...departmentDomain,
    issues: [{ ...departmentDomain.issues[0], actions: undefined }],
  }, 'D-02'),
  /企业初始化契约不完整/,
);

function hostNode(type) {
  return { type, children: [], parent: null, props: {}, text: '' };
}
const renderer = createRenderer({
  patchProp(node, key, _old, value) { node.props[key] = value; },
  insert(node, parent, anchor) {
    if (node.parent) {
      const old = node.parent.children.indexOf(node);
      if (old >= 0) node.parent.children.splice(old, 1);
    }
    node.parent = parent;
    const index = anchor ? parent.children.indexOf(anchor) : -1;
    if (index >= 0) parent.children.splice(index, 0, node);
    else parent.children.push(node);
  },
  remove(node) {
    if (!node.parent) return;
    const index = node.parent.children.indexOf(node);
    if (index >= 0) node.parent.children.splice(index, 1);
    node.parent = null;
  },
  createElement: hostNode,
  createText: value => ({ ...hostNode('text'), text: value }),
  createComment: value => ({ ...hostNode('comment'), text: value }),
  setText(node, value) { node.text = value; },
  setElementText(node, value) { node.text = value; node.children = []; },
  parentNode: node => node.parent,
  nextSibling: node => node.parent?.children[node.parent.children.indexOf(node) + 1] || null,
  querySelector: () => null,
  setScopeId() {},
  cloneNode: node => ({ ...node, props: { ...node.props }, children: [...node.children], parent: null }),
  insertStaticContent(_html, parent) {
    const node = hostNode('static');
    node.parent = parent;
    parent.children.push(node);
    return [node, node];
  },
});
const rootNode = hostNode('root');
const emitted = [];
const wrapper = defineComponent({
  render: () => h(EnterpriseInitializationPanel, {
    onOpenAction: action => emitted.push(action),
  }),
});
const app = renderer.createApp(wrapper);
app.mount(rootNode);
const tick = async () => {
  for (let index = 0; index < 8; index += 1) await nextTick();
};
const all = (node, rows = []) => {
  rows.push(node);
  node.children.forEach(child => all(child, rows));
  return rows;
};
const textOf = node => node.text + node.children.map(textOf).join('');
const buttons = () => all(rootNode).filter(node => node.type === 'test-button');
const buttonByText = label => buttons().find(node => textOf(node).includes(label));
const waitFor = async (predicate, label) => {
  for (let index = 0; index < 100; index += 1) {
    if (predicate()) return;
    await tick();
    await new Promise(resolve => setTimeout(resolve, 0));
  }
  assert.fail(`timed out waiting for ${label}`);
};

await waitFor(() => pending.length === 1, 'the light catalog request');
assert.equal(pending[0].body.intent, 'enterprise.initialization.catalog.get');
pending[0].resolve(catalogue);
await waitFor(() => textOf(rootNode).includes('当前公司：示例企业'), 'the catalog response');
assert.equal(pending.length, 1, 'opening the page must not diagnose any domain');
assert.match(textOf(rootNode), /企业基本资料/);
assert.match(textOf(rootNode), /审批配置/);
assert.doesNotMatch(textOf(rootNode), /需要了解的事项/);

buttonByText('组织部门').props.onClick();
await waitFor(() => pending.length === 2, 'the selected domain request');
assert.equal(pending[1].body.intent, 'enterprise.initialization.domain.get');
assert.deepEqual(pending[1].body.params, { domain_id: 'D-02' });
pending[1].resolve(departmentDomain);
await waitFor(() => textOf(rootNode).includes('部门负责人归属异常'), 'the domain response');
assert.match(textOf(rootNode), /配置存在问题/);
assert.match(textOf(rootNode), /配置问题/);
assert.match(textOf(rootNode), /已有 1 项部门归属异常需要处理/);
assert.doesNotMatch(textOf(rootNode), /invalid_reference_count/);
const actionButtons = buttons().filter(node => textOf(node).includes('配置组织架构'));
assert.equal(actionButtons.length, 1, 'the issue owns its remediation action');
assert.equal(
  actionButtons[0].props['data-issue-action'],
  'smart_construction_core.action_sc_organization_department',
);
actionButtons[0].props.onClick();
assert.equal(emitted.length, 1);
assert.equal(
  emitted[0].target.action_xmlid,
  'smart_construction_core.action_sc_organization_department',
);
assert.equal(
  emitted[0].target.entry_target.scene_key,
  'entry.smart_construction_core.action_sc_organization_department',
);
const maintenanceButtons = buttons().filter(
  node => node.props['data-maintenance-action'] === 'smart_construction_core.action_sc_product_system_parameter_v1',
);
assert.equal(maintenanceButtons.length, 1, 'ready-for-edit actions remain available');
assert.match(textOf(rootNode), /日常配置维护/);
maintenanceButtons[0].props.onClick();
assert.equal(emitted.length, 2);

buttonByText('企业基本资料').props.onClick();
await waitFor(() => pending.length === 3, 'the second domain request');
assert.deepEqual(pending[2].body.params, { domain_id: 'D-01' });
pending[2].resolve(identityDomain);
await waitFor(() => textOf(rootNode).includes('账期 30 天'), 'the ready domain response');
assert.doesNotMatch(textOf(rootNode), /待处理问题/);
assert.match(textOf(rootNode), /日常配置维护/);
assert.equal(
  buttons().filter(node => node.props['data-maintenance-action'] === 'smart_construction_core.action_sc_product_system_parameter_v1').length,
  1,
);
console.log('[enterprise_readiness_component_test] PASS catalog-on-demand, readable detail, issue and maintenance actions cases=9');
app.unmount();

const sidebarNode = hostNode('root');
let openedConfiguration = 0;
const sidebar = renderer.createApp(defineComponent({
  render: () => h(EnabledEnterpriseScenes, { onConfigure: () => { openedConfiguration += 1; } }),
}));
function scenarioCatalog(companyId, allowed) {
  const scene = (scene_key, name, tenant_enabled) => ({
    scene_key, name, tenant_enabled, configured_enabled: tenant_enabled,
    enablement_scope: 'business.v1', status_label: '配置状态', release_label: '已发布',
    center_key: 'project', center_label: '项目中心', center_sequence: 1, scenario_sequence: 1,
    menus: [{ menu_xmlid: 'test.project.operation', enablement_scope: 'business.menu.v1',
      label: '办理单据', configured_enabled: true, effective_enabled: false,
      status_label: '当前未生效', actions: [] }],
    actions: [], product_qualification: { status: 'qualified', label: '成立', reason_code: 'PRODUCT_QUALIFIED', evidence: {} },
    enablement_blockers: [], enable_allowed: true,
  });
  return {
    contract_version: 'scenario_activation_catalog.v5', published_page_count: 2,
    published_snapshot: { snapshot_id: 1, version: 'v1', fingerprint: 'v1', applied: true },
    catalog_status: 'ready', catalog_blockers: [],
    catalog_presentation: { title: '场景', summary: '企业场景', empty_label: '暂无场景' },
    catalog_cardinality: { published_page_count: 2, scenario_bound_page_count: 2,
      unscenarioized_published_page_count: 0, center_count: 1, business_scenario_count: 2,
      actionable_business_scenario_count: 0 },
    company_id: companyId, actor: { user_id: 9, can_manage_enterprise_configuration: allowed },
    target_scope: { company_id: companyId, is_global_product_release: false,
      target_role_scope: { mode: 'not_role_scoped' } },
    business_scenarios: [scene('project.initiation', '项目立项', true), scene('project.stopped', '已停用场景样例', false)],
    business_centers: [{ key: 'project', name: '项目中心', sequence: 1,
      scene_keys: ['project.initiation', 'project.stopped'], scene_count: 2, enabled_scene_count: 1,
      configured_enabled: true, status: 'partial', status_label: '部分启用', recommended: false, enable_allowed: true }],
    center_activation: { contract_version: 'scenario_center_activation.v2', title: '场景', description: '业务场景',
      selection_label: '请选择', selection_count_label: '业务中心', apply_label: '保存',
      intent: 'scenario.activation.centers.set', recommended_center_keys: [] },
  };
}
const beforeSidebar = pending.length;
sidebar.mount(sidebarNode);
await waitFor(() => pending.length === beforeSidebar + 1, 'sidebar scenario catalog');
assert.equal(pending.at(-1).body.intent, 'scenario.activation.catalog.get');
assert.deepEqual(pending.at(-1).body.params, { company_id: 1 });
pending.at(-1).resolve(scenarioCatalog(1, true));
await waitFor(() => textOf(sidebarNode).includes('项目立项'), 'enabled scenario name for the configuration administrator');
assert.match(textOf(sidebarNode), /企业已启用场景 · 1 项/);
assert.doesNotMatch(textOf(sidebarNode), /已停用场景样例|办理单据/);
const sidebarButtons = all(sidebarNode).filter(node => node.type === 'test-button');
assert.deepEqual(sidebarButtons.map(textOf), ['打开企业初始化', '刷新场景']);
sidebarButtons[0].props.onClick();
assert.equal(openedConfiguration, 1);
assert.equal(pending.length, beforeSidebar + 1, 'the configuration link submits no business action');
sidebarButtons[1].props.onClick();
await waitFor(() => pending.length === beforeSidebar + 2, 'read-only sidebar refresh');
assert.equal(pending.at(-1).body.intent, 'scenario.activation.catalog.get');
pending.at(-1).resolve(scenarioCatalog(1, true));
await waitFor(() => textOf(sidebarNode).includes('项目立项'), 'refreshed sidebar catalog');

session.recordContext = { ...session.recordContext, company_id: 2 };
await waitFor(() => pending.length === beforeSidebar + 3, 'new company scenario catalog');
assert.deepEqual(pending.at(-1).body.params, { company_id: 2 });
assert.doesNotMatch(textOf(sidebarNode), /项目立项/);
pending.at(-1).resolve(scenarioCatalog(2, false));
await waitFor(() => !all(sidebarNode).some(node => node.type === 'test-disclosure'), 'non-admin sidebar absence');
assert.doesNotMatch(textOf(sidebarNode), /企业已启用场景|项目立项/);
sidebar.unmount();
console.log('[enterprise_scene_sidebar_component_test] PASS enabled scenario display, company switch, authority and configuration link');
fs.rmSync(temporary, { recursive: true, force: true });
