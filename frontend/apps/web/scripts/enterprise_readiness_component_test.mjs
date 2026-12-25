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
export { default as EnterpriseSidebarCatalog } from ${JSON.stringify(
  path.join(root, 'frontend/apps/web/src/components/product-shell/EnterpriseSidebarCatalog.vue'),
)};
export { default as ScenarioActivationPanel } from ${JSON.stringify(
  path.join(root, 'frontend/apps/web/src/components/scene/ScenarioActivationPanel.vue'),
)};
export { useSessionStore } from ${JSON.stringify(
  path.join(root, 'frontend/apps/web/src/stores/session.ts'),
)};
export { requireEnterpriseInitializationCatalog, requireEnterpriseInitializationDomain } from ${JSON.stringify(
  path.join(root, 'frontend/apps/web/src/composables/useEnterpriseReadiness.ts'),
)};
export { classifyRouteFailure, routeFailurePresentation } from ${JSON.stringify(
  path.join(root, 'frontend/apps/web/src/app/routeFailure.ts'),
)};
export { createApp, createRenderer, defineComponent, h, nextTick, ref } from 'vue';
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
  setup(_, { attrs, slots }) { return () => h('test-state', attrs, [attrs.label, slots.actions?.()]); },
});`;
const disclosureStub = `
import { defineComponent, h } from 'vue';
export default defineComponent({
  name: 'ScDisclosure', inheritAttrs: false,
  props: { title: { type: String, default: '' } },
  setup(props, { attrs, slots }) {
    return () => h('test-disclosure', attrs, [h('strong', props.title), slots.default?.()]);
  },
});`;
const checkboxStub = `
import { defineComponent, h } from 'vue';
export default defineComponent({
  name: 'ScCheckbox', inheritAttrs: false,
  props: { checked: Boolean, disabled: Boolean, label: { type: String, default: '' } },
  emits: ['update:checked'],
  setup(props, { emit }) {
    return () => h('test-checkbox', {
      checked: props.checked,
      disabled: props.disabled,
      onClick: () => { if (!props.disabled) emit('update:checked', !props.checked); },
    }, props.label);
  },
});`;
const switchStub = `
import { defineComponent, h } from 'vue';
export default defineComponent({
  name: 'ScSwitch', inheritAttrs: false,
  props: { modelValue: Boolean, disabled: Boolean },
  emits: ['update:modelValue'],
  setup(props, { attrs, emit }) {
    return () => h('test-switch', {
      ...attrs,
      checked: props.modelValue,
      disabled: props.disabled,
      onClick: () => { if (!props.disabled) emit('update:modelValue', !props.modelValue); },
    });
  },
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
        if (args.path.endsWith('/ScInlineState.vue')) {
          return { contents: stateStub, loader: 'js', resolveDir: path.dirname(args.path) };
        }
        if (args.path.endsWith('/ScDisclosure.vue')) {
          return { contents: disclosureStub, loader: 'js', resolveDir: path.dirname(args.path) };
        }
        if (args.path.endsWith('/ScCheckbox.vue')) {
          return { contents: checkboxStub, loader: 'js', resolveDir: path.dirname(args.path) };
        }
        if (args.path.endsWith('/ScSwitch.vue')) {
          return { contents: switchStub, loader: 'js', resolveDir: path.dirname(args.path) };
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
  EnterpriseSidebarCatalog,
  ScenarioActivationPanel,
  useSessionStore,
  requireEnterpriseInitializationCatalog,
  requireEnterpriseInitializationDomain,
  classifyRouteFailure,
  routeFailurePresentation,
  createApp,
  createRenderer,
  defineComponent,
  h,
  nextTick,
  ref,
  createPinia,
  setActivePinia,
} = await import(pathToFileURL(output));
assert.equal(classifyRouteFailure({ status: 500 }).kind, 'service');
assert.ok(routeFailurePresentation('service').message.trim());
assert.equal(classifyRouteFailure({ status: 403 }).kind, 'forbidden');
assert.ok(routeFailurePresentation('forbidden').message.trim());

const pending = [];
globalThis.fetch = ((_url, init) => new Promise((resolve, reject) => {
  pending.push({
    body: JSON.parse(String(init.body)),
    resolve: data => resolve(new Response(JSON.stringify({ ok: true, data, meta: {} }), {
      status: 200,
      headers: { 'content-type': 'application/json' },
    })),
    resolveHttp: (status, body) => resolve(new Response(JSON.stringify(body), {
      status,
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
  domain: {
    domain_id: 'D-02',
    key: 'organization.department',
    label: '组织部门',
    group_key: 'foundation',
    group_label: '企业与组织',
    sequence: 30,
  },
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
    required_for_start: true,
  }],
  issues: [{
    code: 'INITIALIZATION_FACT_INVALID',
    title: '部门负责人归属异常',
    severity: 'error',
    severity_label: '配置问题',
    blocking: true,
    blocking_label: '必须处理',
    blocking_reason: '部门归属异常会导致组织权限错误。',
    message: '部门上级和负责人必须属于当前公司。',
    fact_id: 'department_structure',
    action_key: 'organization.department',
    actions: [organizationAction],
  }],
  actions: [organizationAction, systemParameterAction],
  evaluated_at: '2026-12-17 00:00:01',
};
const departmentCatalogDomain = {
  ...departmentDomain.domain,
  read_intent: 'enterprise.initialization.domain.get',
  status: departmentDomain.status,
  status_label: departmentDomain.status_label,
  summary: departmentDomain.summary,
  facts: departmentDomain.facts,
  facts_toggle_label: '查看当前配置（1 项）',
  issues: departmentDomain.issues,
  primary_action: organizationAction,
};
const identityDomain = {
  contract_version: 'enterprise_initialization.v1',
  company: companies,
  domain: {
    domain_id: 'D-01',
    key: 'enterprise.identity',
    label: '企业基本资料',
    group_key: 'foundation',
    group_label: '企业与组织',
    sequence: 10,
  },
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
    required_for_start: false,
  }],
  issues: [],
  actions: [systemParameterAction],
  evaluated_at: '2026-12-17 00:00:02',
};
const identityCatalogDomain = {
  ...identityDomain.domain,
  read_intent: 'enterprise.initialization.domain.get',
  status: identityDomain.status,
  status_label: identityDomain.status_label,
  summary: identityDomain.summary,
  facts: identityDomain.facts,
  facts_toggle_label: '查看当前配置（1 项）',
  issues: identityDomain.issues,
  primary_action: null,
};
const catalogue = {
  contract_version: 'enterprise_initialization.v1',
  company: companies,
  domains: [identityCatalogDomain, departmentCatalogDomain],
  blocking_issue_count: 1,
  start_ready: false,
  presentation: {
    title: '企业初始化',
    description: '按顺序确认配置。',
    company_context: '当前公司：示例企业。',
    refresh_label: '重新检查',
    rechecking_label: '正在重新检查…',
    loading_label: '正在检查企业配置…',
    error_label: '企业配置检查失败',
    retry_label: '重试',
    forbidden_label: '当前账号无权查看企业初始化配置。',
    issues_label: '需要处理的问题',
    blocking_notice: '开始使用前，还有 1 项必须处理。',
    start: {
      label: '开始使用系统',
      title: '暂时还不能开始使用',
      description: '请先处理必须事项。',
    },
  },
  evaluated_at: '2026-12-17 00:00:00',
};
const readyCatalogue = {
  ...catalogue,
  domains: catalogue.domains.map(domain => ({
    ...domain,
    status: 'ready',
    status_label: '已就绪',
    issues: [],
    primary_action: null,
  })),
  blocking_issue_count: 0,
  start_ready: true,
  presentation: {
    ...catalogue.presentation,
    blocking_notice: '',
    start: {
      ...catalogue.presentation.start,
      title: '已具备开始使用条件',
      description: '企业基础配置已可支持首次使用。',
    },
  },
};

requireEnterpriseInitializationCatalog(catalogue);
const businessScopeAction = {
  ...organizationAction,
  key: 'business.scope',
  label: '选择业务中心',
  target: {
    ...organizationAction.target,
    entry_target: {
      type: 'admin_surface',
      surface: 'business_config',
      route: '/admin/enterprise-initialization/business-scope',
    },
  },
};
requireEnterpriseInitializationCatalog({
  ...catalogue,
  domains: [{
    ...departmentCatalogDomain,
    primary_action: businessScopeAction,
  }],
});
assert.throws(
  () => requireEnterpriseInitializationCatalog({
    ...catalogue,
    start_ready: 'yes',
  }),
  /企业初始化契约不完整/,
);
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
let started = 0;
const wrapper = defineComponent({
  render: () => h(EnterpriseInitializationPanel, {
    onOpenAction: action => emitted.push(action),
    onStart: () => { started += 1; },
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
assert.match(textOf(rootNode), /正在加载企业初始化配置/);
pending[0].resolve(catalogue);
await waitFor(() => textOf(rootNode).includes('当前公司：示例企业'), 'the catalog response');
assert.equal(pending.length, 1, 'opening the page must not diagnose any domain');
assert.match(textOf(rootNode), /企业基本资料/);
assert.match(textOf(rootNode), /组织部门/);
assert.match(textOf(rootNode), /开始使用前，还有 1 项必须处理/);
assert.match(textOf(rootNode), /配置存在问题/);
assert.match(textOf(rootNode), /部门负责人归属异常/);
assert.match(textOf(rootNode), /部门归属异常会导致组织权限错误/);
assert.match(textOf(rootNode), /必须处理/);
assert.match(textOf(rootNode), /查看当前配置/);
assert.doesNotMatch(textOf(rootNode), /invalid_reference_count/);
assert.doesNotMatch(textOf(rootNode), /打开一个领域后|日常配置维护/);
const actionButtons = buttons().filter(node => textOf(node).includes('配置组织架构'));
assert.equal(actionButtons.length, 1, 'the page shows the next action without another request');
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
assert.equal(buttonByText('开始使用系统').props.disabled, true);
assert.equal(pending.length, 1, 'the next action must not fetch a second diagnosis');

buttonByText('重新检查').props.onClick();
await waitFor(() => pending.length === 2, 'the readiness refresh request');
assert.match(textOf(rootNode), /当前公司：示例企业/);
assert.match(textOf(rootNode), /正在重新检查/);
assert.equal(buttonByText('开始使用系统').props.disabled, true);
pending[1].resolveHttp(500, {
  ok: false,
  error: { code: 500, reason_code: 'TEMPORARY_FAILURE', message: 'temporary failure' },
});
await waitFor(() => textOf(rootNode).includes('服务端暂时无法完成请求'), 'generic service feedback');
assert.ok(buttonByText('重试'));
buttonByText('重试').props.onClick();
await waitFor(() => pending.length === 3, 'the retried readiness request');
assert.match(textOf(rootNode), /重新检查/);
pending[2].resolve(readyCatalogue);
await waitFor(() => textOf(rootNode).includes('已具备开始使用条件'), 'the ready catalog');
assert.equal(buttonByText('开始使用系统').props.disabled, false);
buttonByText('开始使用系统').props.onClick();
assert.equal(started, 1);
session.recordContext = { ...session.recordContext, company_id: 2 };
await waitFor(() => pending.length === 4, 'company transition request');
assert.match(textOf(rootNode), /正在加载企业初始化配置/);
pending[3].resolveHttp(403, {
  ok: false,
  error: { code: 403, reason_code: 'FORBIDDEN', message: 'forbidden' },
});
await waitFor(() => textOf(rootNode).includes('当前账号无权访问该内容'), 'generic forbidden feedback');
console.log('[enterprise_readiness_component_test] PASS direct status, user action, progressive detail, generic feedback and readiness cases=14');
app.unmount();
session.recordContext = {
  company_id: 1,
  company_name: '示例企业',
  selected: null,
};
fs.rmSync(temporary, { recursive: true, force: true });
function scenarioCatalog(companyId, allowed) {
  const placement = (center_key, center_label, center_sequence, menu_xmlid, configured_enabled, effective_enabled) => ({
    center_key,
    center_label,
    center_sequence,
    menus: [{
        menu_xmlid,
        enablement_scope: 'business.menu.v1',
        sequence: 1,
        label: '办理单据',
        configured_enabled,
        effective_enabled,
        status_label: effective_enabled ? '本企业已启用' : '所属业务中心已停用',
        actions: [{ key: effective_enabled ? 'disable' : 'enable', label: effective_enabled ? '停用菜单' : '启用菜单',
          enabled: !effective_enabled }],
      }],
    released_menu_count: 1,
    effective_menu_count: effective_enabled ? 1 : 0,
    effective_enabled,
    status_label: effective_enabled ? '本企业已启用' : '所属业务中心已停用',
  });
  const scene = (scene_key, name, configured_enabled, effective_enabled, placements, crossCenter = false) => ({
    scene_key, name, configured_enabled, effective_enabled,
    enablement_scope: 'business.v1', status_label: '配置状态', release_label: '已发布',
    scenario_sequence: 1, released_menu_count: placements.length,
    placements,
    center_keys: placements.map(item => item.center_key),
    cross_center: crossCenter,
    cross_center_label: crossCenter ? '场景开关同时影响 2 个业务中心：项目中心、财务中心' : '',
    actions: [{ key: configured_enabled ? 'disable' : 'enable', label: configured_enabled ? '停用' : '启用',
      enabled: !configured_enabled }],
    product_qualification: { status: 'qualified', label: '成立', reason_code: 'PRODUCT_QUALIFIED', evidence: {} },
    enablement_blockers: [], enable_allowed: true,
  });
  const initiation = scene('project.initiation', '项目立项', true, false, [
    placement('project', '项目中心', 1, 'test.project.operation', false, false),
    placement('finance', '财务中心', 2, 'test.finance.operation', false, false),
  ], true);
  const stopped = scene('project.stopped', '已停用场景样例', false, false, [
    placement('project', '项目中心', 1, 'test.project.operation', false, false),
  ]);
  return {
    contract_version: 'scenario_activation_catalog.v7', published_page_count: 2,
    published_snapshot: { snapshot_id: 1, version: 'v1', fingerprint: 'v1', applied: true },
    catalog_status: 'ready', catalog_blockers: [],
    catalog_presentation: { title: '场景', summary: '企业场景', empty_label: '暂无场景' },
    catalog_cardinality: { published_page_count: 2, scenario_bound_page_count: 2,
      unscenarioized_published_page_count: 0, center_count: 2, business_scenario_count: 2,
      configured_business_scenario_count: 1, effective_business_scenario_count: 0,
      placement_scenario_count: 3, actionable_business_scenario_count: 2 },
    company_id: companyId, actor: {
      user_id: 9,
      can_manage_enterprise_configuration: allowed,
      read_only_notice: allowed ? '' : '当前账号仅可查看本企业业务场景配置。',
    },
    target_scope: { company_id: companyId, is_global_product_release: false,
      target_role_scope: {
        mode: 'not_role_scoped',
        meaning: '本页只决定当前企业启用哪些业务；用户能否办理由企业角色授权决定，可操作哪些数据由数据权限决定。',
      } },
    business_scenarios: [initiation, stopped],
    business_centers: [
      { key: 'project', name: '项目中心', sequence: 1,
        scene_keys: ['project.initiation', 'project.stopped'], scene_count: 2, enabled_scene_count: 0,
        configured_enabled: true, status: 'selected', status_label: '本企业已启用，当前无启用场景',
        recommended: false, enable_allowed: true },
      { key: 'finance', name: '财务中心', sequence: 2,
        scene_keys: ['project.initiation'], scene_count: 1, enabled_scene_count: 0,
        configured_enabled: false, status: 'not_enabled', status_label: '已停用',
        recommended: false, enable_allowed: true },
    ],
    center_activation: { contract_version: 'scenario_center_activation.v3', title: '场景', description: '业务场景',
      selection_label: '请选择', selection_count_label: '业务中心', apply_label: '保存',
      intent: 'scenario.activation.centers.set', selection_confirmed: false, recommended_center_keys: [] },
  };
}

const sidebarNode = hostNode('root');
const sidebarSearch = ref('');
const authorizedMenu = {
  key: 'configuration', label: '产品配置', order: 0, parentChain: [], children: [],
  menuId: 42, actionId: 52, icon: null, route: '/admin/enterprise-initialization',
  authority: { state: 'allowed', source: 'test', key: 'configuration' }, state: 'enabled', disabledReason: null,
  source: { key: 'configuration' },
};
const renderMenu = nodes => nodes.map(node => h('test-menu', { route: node.route }, [
  node.label,
  ...renderMenu(node.children),
]));
const sidebar = renderer.createApp(defineComponent({
  render: () => h(EnterpriseSidebarCatalog, {
    navigation: [authorizedMenu],
    search: sidebarSearch.value,
  }, {
    default: ({ menuSearchNodes }) => renderMenu(menuSearchNodes),
  }),
}));
const beforeSidebar = pending.length;
sidebar.mount(sidebarNode);
await tick();
assert.equal(pending.length, beforeSidebar, 'navigation rendering must not request the enterprise scene catalog');
assert.match(textOf(sidebarNode), /产品配置/);
assert.doesNotMatch(textOf(sidebarNode), /项目立项/);

sidebarSearch.value = '项目';
await tick();
assert.doesNotMatch(textOf(sidebarNode), /产品配置/);
sidebarSearch.value = '产品';
await tick();
assert.match(textOf(sidebarNode), /产品配置/);
assert.equal(pending.length, beforeSidebar, 'searching must not request the enterprise scene catalog');
sidebar.unmount();
console.log('[enterprise_scene_sidebar_component_test] PASS authorized canonical navigation and text filtering');

session.recordContext = {
  company_id: 1,
  company_name: '示例企业',
  selected: null,
};
const scopeRoot = hostNode('root');
const beforeScope = pending.length;
const scopeApp = renderer.createApp(defineComponent({
  render: () => h(ScenarioActivationPanel),
}));
scopeApp.mount(scopeRoot);
await waitFor(() => pending.length === beforeScope + 1, 'the business scope catalog request');
const scopeRequest = pending.at(-1);
assert.equal(scopeRequest.body.intent, 'scenario.activation.catalog.get');
scopeRequest.resolve(scenarioCatalog(1, true));
await waitFor(
  () => textOf(scopeRoot).includes('项目中心'),
  'the business scope selection panel',
);
assert.match(textOf(scopeRoot), /0\/2 个场景已启用/);
assert.match(textOf(scopeRoot), /2 个场景 · 企业已启用 0 个/);
assert.match(textOf(scopeRoot), /1 个菜单 · 企业已启用 0 个/);
assert.match(
  textOf(scopeRoot),
  /本页只决定当前企业启用哪些业务；用户能否办理由企业角色授权决定，可操作哪些数据由数据权限决定。/,
);
const switches = all(scopeRoot).filter(node => node.type === 'test-switch');
assert.equal(
  switches.some(node => node.props['aria-label'] === '切换业务中心：项目中心'),
  true,
  'the business center is controlled by a row-level switch',
);
assert.equal(
  switches.some(node => node.props['aria-label'] === '切换业务场景：项目立项'),
  true,
  'a business scenario is controlled directly in the tree',
);
assert.equal(
  switches.some(node => node.props['aria-label'] === '切换业务菜单：办理单据'),
  true,
  'a concrete menu entry is controlled directly in the tree',
);
assert.match(
  textOf(scopeRoot),
  /场景开关同时影响 2 个业务中心：项目中心、财务中心/,
  'a cross-center scene declares the centers affected by its shared switch',
);
assert.equal(
  all(scopeRoot).some(node => node.type === 'test-button' && textOf(node) === '保存'),
  false,
  'direct switches do not require a separate detail edit or save step',
);
scopeApp.unmount();
console.log('[enterprise_business_scope_component_test] PASS center, scenario and menu switches render directly in the published tree');

session.loadAppInit = async () => {};

const normalBefore = scenarioCatalog(1, true);
const normalAfter = scenarioCatalog(1, true);
const normalStopped = normalAfter.business_scenarios.find(row => row.scene_key === 'project.stopped');
normalStopped.configured_enabled = true;
normalStopped.effective_enabled = true;
normalStopped.status_label = '本企业已启用';
normalStopped.actions = [{ key: 'disable', label: '停用', enabled: false }];
const normalPlacement = normalStopped.placements[0];
normalPlacement.effective_enabled = true;
normalPlacement.effective_menu_count = 1;
normalPlacement.status_label = '本企业已启用';
normalPlacement.menus[0].configured_enabled = true;
normalPlacement.menus[0].effective_enabled = true;
normalPlacement.menus[0].status_label = '本企业已启用';
normalPlacement.menus[0].actions = [{ key: 'disable', label: '停用菜单', enabled: false }];
normalAfter.business_centers[0].enabled_scene_count = 1;
normalAfter.business_centers[0].status = 'partial';
normalAfter.business_centers[0].status_label = '部分场景已启用';
normalAfter.catalog_cardinality.configured_business_scenario_count = 2;
normalAfter.catalog_cardinality.effective_business_scenario_count = 1;

const allMenusBefore = scenarioCatalog(1, true);
const allMenusAfter = scenarioCatalog(1, true);
const allMenusStopped = allMenusAfter.business_scenarios.find(row => row.scene_key === 'project.stopped');
allMenusStopped.configured_enabled = true;
allMenusStopped.status_label = '已配置启用，全部菜单已停用';
allMenusStopped.actions = [{ key: 'disable', label: '停用', enabled: false }];
allMenusStopped.placements[0].status_label = '本中心菜单均已停用';
allMenusAfter.catalog_cardinality.configured_business_scenario_count = 2;

const disabledCenterBefore = scenarioCatalog(1, true);
disabledCenterBefore.business_scenarios[0].placements[1].menus[0].label = '财务办理单据';
const disabledCenterAfter = scenarioCatalog(1, true);
disabledCenterAfter.business_scenarios[0].placements[1].menus[0].label = '财务办理单据';
const disabledCenterMenu = disabledCenterAfter.business_scenarios[0].placements[1].menus[0];
disabledCenterMenu.configured_enabled = true;
disabledCenterMenu.status_label = '所属业务中心已停用';
disabledCenterMenu.actions = [{ key: 'disable', label: '停用菜单', enabled: false }];

const receiptCases = [
  {
    initial: normalBefore,
    updated: normalAfter,
    sceneKey: 'project.stopped',
    ariaLabel: '切换业务场景：已停用场景样例',
    targetState: true,
    effectiveEnabled: true,
    expectedState: 'success',
    expectedLabel: '已回读：本企业已启用该业务场景 · 公司 1 · ir.config_parameter · 本次操作不改变用户授权',
  },
  {
    initial: allMenusBefore,
    updated: allMenusAfter,
    sceneKey: 'project.stopped',
    ariaLabel: '切换业务场景：已停用场景样例',
    targetState: true,
    effectiveEnabled: false,
    expectedState: 'info',
    expectedLabel: '已保存启用，但尚未生效：已配置启用，全部菜单已停用 · 公司 1 · ir.config_parameter · 本次操作不改变用户授权',
  },
  {
    initial: disabledCenterBefore,
    updated: disabledCenterAfter,
    sceneKey: 'project.initiation',
    menuXmlid: 'test.finance.operation',
    ariaLabel: '切换业务菜单：财务办理单据',
    targetState: true,
    effectiveEnabled: false,
    expectedState: 'info',
    expectedLabel: '已保存启用，但尚未生效：所属业务中心已停用 · 公司 1 · ir.config_parameter · 本次操作不改变用户授权',
  },
];

for (const receiptCase of receiptCases) {
  const rootNode = hostNode('root');
  const beforeMount = pending.length;
  const app = renderer.createApp(defineComponent({
    render: () => h(ScenarioActivationPanel),
  }));
  app.mount(rootNode);
  await waitFor(
    () => pending.length === beforeMount + 1,
    `scenario receipt catalog for ${receiptCase.ariaLabel}`,
  );
  assert.equal(pending.at(-1).body.intent, 'scenario.activation.catalog.get');
  pending.at(-1).resolve(receiptCase.initial);
  await waitFor(() => textOf(rootNode).includes('项目中心'), 'scenario receipt panel');

  const control = all(rootNode).find(node => (
    node.type === 'test-switch' && node.props?.['aria-label'] === receiptCase.ariaLabel
  ));
  assert.ok(control, receiptCase.ariaLabel);
  const beforeMutation = pending.length;
  control.props.onClick();
  await waitFor(
    () => pending.length === beforeMutation + 1
      && pending.at(-1).body.intent === 'scenario.activation.set',
    `mutation for ${receiptCase.ariaLabel}`,
  );
  const mutation = pending.at(-1);
  const beforeRefresh = pending.length;
  const enablementScope = receiptCase.menuXmlid ? 'business.menu.v1' : 'business.v1';
  const storedKey = receiptCase.menuXmlid
    ? `${enablementScope}:${receiptCase.sceneKey}:${receiptCase.menuXmlid}`
    : `business.v1:${receiptCase.sceneKey}`;
  mutation.resolve({
    ...(receiptCase.menuXmlid ? { menu_xmlid: receiptCase.menuXmlid } : {}),
    scene_key: receiptCase.sceneKey,
    stored_scene_key: storedKey,
    enablement_scope: enablementScope,
    enabled: receiptCase.targetState,
    target_scope: {
      kind: 'enterprise_scenario_enablement',
      company_id: 1,
      company_name: '示例企业',
      is_global_product_release: false,
      source: 'res.company + ir.config_parameter',
      target_role_scope: {
        mode: 'not_role_scoped',
        target_role_key: '',
        reason_code: 'SCENARIO_ENABLEMENT_COMPANY_SCOPED',
        meaning: 'company scoped',
      },
    },
    catalog_readback: {
      company_id: 1,
      scene_key: receiptCase.sceneKey,
      ...(receiptCase.menuXmlid ? { menu_xmlid: receiptCase.menuXmlid } : {}),
      configured_enabled: receiptCase.targetState,
      effective_enabled: receiptCase.effectiveEnabled,
      effective_business_scene_count: receiptCase.effectiveEnabled ? 1 : 0,
    },
    readback: {
      ...(receiptCase.menuXmlid ? { menu_xmlid: receiptCase.menuXmlid } : {}),
      enabled: receiptCase.targetState,
      company_id: 1,
      requested_scene_key: receiptCase.sceneKey,
      stored_scene_key: storedKey,
      enablement_scope: enablementScope,
      target_state: receiptCase.targetState,
      source: 'ir.config_parameter',
      storage_key: `sc.scene.tenant.enablement.1.${storedKey}`,
      write_committed: true,
      access_granted: false,
    },
  });
  await waitFor(
    () => pending.length === beforeRefresh + 1
      && pending.at(-1).body.intent === 'scenario.activation.catalog.get',
    `refresh for ${receiptCase.ariaLabel}`,
  );
  pending.at(-1).resolve(receiptCase.updated);
  await waitFor(
    () => textOf(rootNode).includes(receiptCase.expectedLabel),
    receiptCase.expectedLabel,
  );
  const receipt = all(rootNode).find(node => (
    node.type === 'test-state' && textOf(node).includes(receiptCase.expectedLabel)
  ));
  assert.equal(receipt?.props?.state, receiptCase.expectedState);
  assert.doesNotMatch(textOf(rootNode), /未授予用户访问权限/);
  app.unmount();
}

const staleReceiptRoot = hostNode('root');
const beforeStaleReceiptMount = pending.length;
const staleReceiptApp = renderer.createApp(defineComponent({
  render: () => h(ScenarioActivationPanel),
}));
staleReceiptApp.mount(staleReceiptRoot);
await waitFor(
  () => pending.length === beforeStaleReceiptMount + 1,
  'stale receipt initial catalog',
);
pending.at(-1).resolve(normalBefore);
await waitFor(() => textOf(staleReceiptRoot).includes('已停用场景样例'), 'stale receipt panel');
const staleReceiptControl = all(staleReceiptRoot).find(node => (
  node.type === 'test-switch' && node.props?.['aria-label'] === '切换业务场景：已停用场景样例'
));
assert.ok(staleReceiptControl, 'stale receipt mutation control');
const beforeStaleReceiptMutation = pending.length;
staleReceiptControl.props.onClick();
await waitFor(
  () => pending.length === beforeStaleReceiptMutation + 1
    && pending.at(-1).body.intent === 'scenario.activation.set',
  'stale receipt mutation',
);
const staleReceiptMutation = pending.at(-1);
const beforeStaleReceiptRefresh = pending.length;
staleReceiptMutation.resolve({
  scene_key: 'project.stopped',
  stored_scene_key: 'business.v1:project.stopped',
  enablement_scope: 'business.v1',
  enabled: true,
  target_scope: {
    kind: 'enterprise_scenario_enablement',
    company_id: 1,
    company_name: '示例企业',
    is_global_product_release: false,
    source: 'res.company + ir.config_parameter',
    target_role_scope: {
      mode: 'not_role_scoped',
      target_role_key: '',
      reason_code: 'SCENARIO_ENABLEMENT_COMPANY_SCOPED',
      meaning: 'company scoped',
    },
  },
  catalog_readback: {
    company_id: 1,
    scene_key: 'project.stopped',
    configured_enabled: true,
    effective_enabled: false,
    effective_business_scene_count: 0,
  },
  readback: {
    enabled: true,
    company_id: 1,
    requested_scene_key: 'project.stopped',
    stored_scene_key: 'business.v1:project.stopped',
    enablement_scope: 'business.v1',
    target_state: true,
    source: 'ir.config_parameter',
    storage_key: 'sc.scene.tenant.enablement.1.business.v1:project.stopped',
    write_committed: true,
    access_granted: false,
  },
});
await waitFor(
  () => pending.length === beforeStaleReceiptRefresh + 1
    && pending.at(-1).body.intent === 'scenario.activation.catalog.get',
  'stale receipt refresh',
);
pending.at(-1).resolve(normalAfter);
await waitFor(
  () => textOf(staleReceiptRoot).includes('本企业已启用'),
  'latest effective catalog after stale receipt',
);
assert.equal(
  all(staleReceiptRoot).filter(node => (
    node.type === 'test-state' && textOf(node).includes('本次操作不改变用户授权')
  )).length,
  0,
  'stale historical receipt is not rendered after the catalog fact changes',
);
assert.doesNotMatch(
  textOf(staleReceiptRoot),
  /已保存启用，但尚未生效|已回读：本企业已启用该业务场景/,
);
staleReceiptApp.unmount();

const duplicateStatusCatalog = scenarioCatalog(1, true);
const duplicateScene = duplicateStatusCatalog.business_scenarios[0];
duplicateScene.effective_enabled = true;
duplicateScene.status_label = '本企业已启用';
duplicateScene.placements.forEach(placement => {
  placement.effective_enabled = true;
  placement.effective_menu_count = 1;
  placement.status_label = '本企业已启用';
  placement.menus[0].configured_enabled = true;
  placement.menus[0].effective_enabled = true;
  placement.menus[0].status_label = '本企业已启用';
  placement.menus[0].actions = [{ key: 'disable', label: '停用菜单', enabled: false }];
});
duplicateStatusCatalog.business_centers[0].enabled_scene_count = 1;
duplicateStatusCatalog.business_centers[1].configured_enabled = true;
duplicateStatusCatalog.business_centers[1].enabled_scene_count = 1;
duplicateStatusCatalog.business_centers[1].status = 'enabled';
duplicateStatusCatalog.business_centers[1].status_label = '本企业已启用';
duplicateStatusCatalog.catalog_cardinality.effective_business_scenario_count = 1;

const duplicateRoot = hostNode('root');
const beforeDuplicateMount = pending.length;
const duplicateApp = renderer.createApp(defineComponent({
  render: () => h(ScenarioActivationPanel),
}));
duplicateApp.mount(duplicateRoot);
await waitFor(
  () => pending.length === beforeDuplicateMount + 1,
  'duplicate-status catalog',
);
pending.at(-1).resolve(duplicateStatusCatalog);
await waitFor(() => textOf(duplicateRoot).includes('项目立项'), 'populated duplicate-status catalog');
assert.doesNotMatch(textOf(duplicateRoot), /项目立项本企业已启用本企业已启用/);
duplicateApp.unmount();

console.log('[enterprise_business_scope_receipt_test] PASS effective state, reasons, authorization wording, stale receipt and deduplicated status');
