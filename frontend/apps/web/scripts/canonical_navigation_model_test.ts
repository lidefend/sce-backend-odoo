import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import type { NavNode } from '@sc/schema';
import { addEnterpriseScenesToBusinessSidebar } from '../src/app/enterpriseScenarioNavigation.ts';
import {
  CanonicalNavigationError,
  canonicalNavigationNodeByMenuId,
  createCanonicalNavigationModel,
  filterCanonicalNavigationByText,
} from '../src/app/canonicalNavigation.ts';
import type { RouteAuthorityContract } from '../src/app/routeAuthority.ts';

const authority: RouteAuthorityContract = {
  contract_version: '2.0.0',
  schema_version: '2.0.0',
  source: 'test',
  principal_scope: { user_id: 50, company_id: 1, role_code: 'admin' },
  primary_actions: [{
    action_xmlid: 'test.action_leaf', route_kind: 'PRIMARY_NAV', menu_id: 3,
    menu_xmlid: 'test.menu_leaf', action_id: 30, name: 'Leaf', model: 'x.test',
    view_modes: ['list'], domain: '', context: '', route: '/a/30?menu_id=3',
    allowed_operation: 'read', required_capability: '', context_requirements: {}, source: 'route_authority',
  }],
  role_home_actions: [], contextual_actions: [], admin_actions: [], denied_actions: [], menu_containers: [],
};

const nav: NavNode[] = [{
  key: 'root', menu_id: 1, label: 'Root', sequence: 20,
  canonical_navigation: {
    schema_version: '1.0', key: 'root', menu_id: 1, action_id: null, parent_chain: [], label: 'Root',
    icon: null, route: null, authority: { state: 'container', source: 'system.init.navigation.nav', key: 'container:1' },
    state: 'container', disabled_reason: null, order: 0,
  },
  children: [{
    key: 'group', menu_id: 2, label: 'Group',
    canonical_navigation: {
      schema_version: '1.0', key: 'group', menu_id: 2, action_id: null,
      parent_chain: [{ key: 'root', menu_id: 1, label: 'Root' }], label: 'Group', icon: null, route: null,
      authority: { state: 'container', source: 'system.init.navigation.nav', key: 'container:2' },
      state: 'container', disabled_reason: null, order: 0,
    },
    children: [{
      key: 'leaf', menu_id: 3, label: 'Leaf', sequence: 7, icon: 'folder',
      meta: { action_id: 30 },
      canonical_navigation: {
        schema_version: '1.0', key: 'leaf', menu_id: 3, action_id: 30,
        parent_chain: [
          { key: 'root', menu_id: 1, label: 'Root' },
          { key: 'group', menu_id: 2, label: 'Group' },
        ],
        label: 'Leaf', icon: 'folder', route: '/a/30?menu_id=3',
        authority: { state: 'allowed', source: 'route_authority', key: 'PRIMARY_NAV:test.menu_leaf:test.action_leaf' },
        state: 'enabled', disabled_reason: null, order: 0,
      },
      children: [],
    }],
  }],
}];

const model = createCanonicalNavigationModel(nav, authority);
assert.equal(model.schemaVersion, '1.0');
assert.deepEqual(model.principal, { userId: 50, companyId: 1, roleCode: 'admin' });
const leaf = canonicalNavigationNodeByMenuId(model.nodes, 3);
assert.ok(leaf);
assert.equal(leaf.state, 'enabled');
assert.equal(leaf.route, '/a/30?menu_id=3');
assert.equal(leaf.authority.key, 'PRIMARY_NAV:test.menu_leaf:test.action_leaf');
assert.deepEqual(leaf.parentChain, [
  { key: 'root', menuId: 1, label: 'Root' },
  { key: 'group', menuId: 2, label: 'Group' },
]);

const syntheticRoot = structuredClone(nav);
syntheticRoot[0].menu_id = undefined;
syntheticRoot[0].key = 'root:synthetic';
if (!syntheticRoot[0].canonical_navigation) throw new Error('test carrier missing');
syntheticRoot[0].canonical_navigation.key = 'root:synthetic';
syntheticRoot[0].canonical_navigation.menu_id = null;
syntheticRoot[0].canonical_navigation.authority.key = 'container:root:synthetic';
const syntheticGroup = syntheticRoot[0].children?.[0];
if (!syntheticGroup?.canonical_navigation) throw new Error('test group carrier missing');
syntheticGroup.canonical_navigation.parent_chain[0] = { key: 'root:synthetic', menu_id: null, label: 'Root' };
const syntheticLeaf = syntheticGroup.children?.[0];
if (!syntheticLeaf?.canonical_navigation) throw new Error('test leaf carrier missing');
syntheticLeaf.canonical_navigation.parent_chain[0] = { key: 'root:synthetic', menu_id: null, label: 'Root' };
assert.equal(createCanonicalNavigationModel(syntheticRoot, authority).nodes[0].menuId, null);

const configuredSyntheticGroup = structuredClone(nav);
const configuredGroup = configuredSyntheticGroup[0].children?.[0] as NavNode & {
  synthetic?: boolean;
  meta?: NavNode['meta'] & { config_menu_id?: number };
};
if (!configuredGroup?.canonical_navigation) throw new Error('test configured synthetic group carrier missing');
configuredGroup.menu_id = 883881237;
configuredGroup.synthetic = true;
configuredGroup.meta = { ...(configuredGroup.meta || {}), synthetic: true, config_menu_id: 2 };
assert.equal(createCanonicalNavigationModel(configuredSyntheticGroup, authority).nodes[0].children[0].menuId, 2);

assert.throws(
  () => createCanonicalNavigationModel(nav, { ...authority, primary_actions: [] }),
  (error) => error instanceof CanonicalNavigationError && error.code === 'CANONICAL_NAVIGATION_AUTHORITY_MISSING',
);

const disabledNav = structuredClone(nav);
const disabledLeaf = disabledNav[0].children?.[0]?.children?.[0] as NavNode & {
  availability_status?: string;
  disabled_reason?: string;
};
if (!disabledLeaf.canonical_navigation) throw new Error('test disabled carrier missing');
disabledLeaf.canonical_navigation.state = 'disabled';
disabledLeaf.canonical_navigation.disabled_reason = 'Backend declared reason';
const disabled = canonicalNavigationNodeByMenuId(createCanonicalNavigationModel(disabledNav, authority).nodes, 3);
assert.equal(disabled?.state, 'disabled');
assert.equal(disabled?.disabledReason, 'Backend declared reason');

disabledLeaf.canonical_navigation.disabled_reason = null;
assert.throws(
  () => createCanonicalNavigationModel(disabledNav, authority),
  (error) => error instanceof CanonicalNavigationError && error.code === 'CANONICAL_NAVIGATION_DISABLED_REASON_MISSING',
);

assert.throws(
  () => createCanonicalNavigationModel([{
    key: 'empty', menu_id: 9, label: 'Empty',
    canonical_navigation: {
      schema_version: '1.0', key: 'empty', menu_id: 9, action_id: null, parent_chain: [], label: 'Empty',
      icon: null, route: null, authority: { state: 'container', source: 'system.init.navigation.nav', key: 'container:9' },
      state: 'container', disabled_reason: null, order: 0,
    },
  }], authority),
  (error) => error instanceof CanonicalNavigationError && error.code === 'CANONICAL_NAVIGATION_EMPTY_NODE',
);

const duplicateNav = structuredClone(nav);
const duplicateLeaf = structuredClone(duplicateNav[0].children?.[0]?.children?.[0]);
if (!duplicateLeaf) throw new Error('test duplicate leaf missing');
duplicateNav[0].children?.[0]?.children?.push(duplicateLeaf);
assert.throws(
  () => createCanonicalNavigationModel(duplicateNav, authority),
  (error) => error instanceof CanonicalNavigationError && error.code === 'CANONICAL_NAVIGATION_IDENTITY_DUPLICATED',
);

// Server-promoted menu containers (route_authority.menu_containers) are
// enabled, route-bearing nodes without their own action (PR #399 semantics).
const promotedAuthority: RouteAuthorityContract = {
  ...structuredClone(authority),
  menu_containers: [{
    action_xmlid: '', route_kind: 'PRIMARY_NAV', menu_id: 2,
    menu_xmlid: 'test.menu_group', action_id: 0, name: 'Group', model: '',
    view_modes: [], domain: '', context: '', route: '/m/2',
    allowed_operation: 'navigate', required_capability: 'menu_container_visible',
    context_requirements: {}, source: 'role_surface.menu_xmlids',
  }],
};
const promotedNav = structuredClone(nav);
const promotedGroup = promotedNav[0].children?.[0];
if (!promotedGroup?.canonical_navigation) throw new Error('test promoted carrier missing');
promotedGroup.canonical_navigation.state = 'enabled';
promotedGroup.canonical_navigation.route = '/m/2';
promotedGroup.canonical_navigation.authority = {
  state: 'allowed', source: 'role_surface.menu_xmlids', key: 'PRIMARY_NAV:test.menu_group:container',
};
const promotedModel = createCanonicalNavigationModel(promotedNav, promotedAuthority);
const promotedNode = canonicalNavigationNodeByMenuId(promotedModel.nodes, 2);
assert.ok(promotedNode);
assert.equal(promotedNode.state, 'enabled');
assert.equal(promotedNode.route, '/m/2');
assert.equal(promotedNode.authority.state, 'allowed');
assert.equal(promotedNode.authority.key, 'PRIMARY_NAV:test.menu_group:container');
assert.equal(promotedNode.actionId, null);

// A childless directory menu stays valid once it carries a container route.
const childlessPromoted = structuredClone(promotedNav);
const childlessGroup = childlessPromoted[0].children?.[0];
if (!childlessGroup) throw new Error('test childless group missing');
childlessGroup.children = [];
const childlessModel = createCanonicalNavigationModel(childlessPromoted, promotedAuthority);
assert.equal(canonicalNavigationNodeByMenuId(childlessModel.nodes, 2)?.children.length, 0);

// The guard must still reject a stale carrier that ignores the promotion.
const stalePromoted = structuredClone(promotedNav);
const staleGroup = stalePromoted[0].children?.[0];
if (!staleGroup?.canonical_navigation) throw new Error('test stale carrier missing');
staleGroup.canonical_navigation.state = 'container';
staleGroup.canonical_navigation.route = null;
staleGroup.canonical_navigation.authority = {
  state: 'container', source: 'system.init.navigation.nav', key: 'container:2',
};
assert.throws(
  () => createCanonicalNavigationModel(stalePromoted, promotedAuthority),
  (error) => error instanceof CanonicalNavigationError && error.code === 'CANONICAL_NAVIGATION_STATE_MISMATCH',
);

// A contract-declared scene entry (no business action, explicit entry_target)
// must project as an enabled target instead of failing closed.
const declaredAuthority: RouteAuthorityContract = {
  ...structuredClone(authority),
  role_home_actions: [{
    action_xmlid: '', route_kind: 'ROLE_HOME_ACTION', menu_id: 1004,
    menu_xmlid: 'smart_construction_core.menu_sc_workspace_home', action_id: 0,
    name: '角色首页', model: '', view_modes: [], domain: '', context: '',
    route: '/s/workspace.home', scene_key: 'workspace.home',
    entry_target: { type: 'scene', scene_key: 'workspace.home', route: '/s/workspace.home' },
    allowed_operation: 'read', required_capability: 'menu_container_visible',
    context_requirements: {}, source: 'nav.declared_entry',
  }],
};
const declaredNav: NavNode[] = [{
  key: 'system.entry.1004', menu_id: 1004, label: '角色首页',
  canonical_navigation: {
    schema_version: '1.0', key: 'system.entry.1004', menu_id: 1004, action_id: null,
    parent_chain: [], label: '角色首页', icon: null, route: '/s/workspace.home',
    authority: {
      state: 'allowed', source: 'nav.declared_entry',
      key: 'ROLE_HOME_ACTION:smart_construction_core.menu_sc_workspace_home:workspace.home',
    },
    state: 'enabled', disabled_reason: null, order: 0,
  },
  children: [],
}];
const declaredModel = createCanonicalNavigationModel(declaredNav, declaredAuthority);
const declaredNode = canonicalNavigationNodeByMenuId(declaredModel.nodes, 1004);
assert.ok(declaredNode);
assert.equal(declaredNode.state, 'enabled');
assert.equal(declaredNode.route, '/s/workspace.home');
assert.equal(declaredNode.actionId, null);
assert.equal(
  declaredNode.authority.key,
  'ROLE_HOME_ACTION:smart_construction_core.menu_sc_workspace_home:workspace.home',
);

// The projection must still reject an actionless leaf with no declared authority.
assert.throws(
  () => createCanonicalNavigationModel(
    structuredClone(declaredNav),
    { ...structuredClone(authority), role_home_actions: [] },
  ),
  (error) => error instanceof CanonicalNavigationError && error.code === 'CANONICAL_NAVIGATION_EMPTY_NODE',
);

const businessRoot = { ...model.nodes[0], key: 'root:scenario_navigation', label: '业务场景' };
const emptyBusinessRoot: NavNode = {
  key: businessRoot.key, menu_id: 888000007, label: businessRoot.label,
  meta: { synthetic: true, node_kind: 'navigation_root', allow_empty_container: true },
  canonical_navigation: {
    schema_version: '1.0', key: businessRoot.key, label: businessRoot.label, menu_id: null,
    action_id: null, parent_chain: [], icon: null, route: null, state: 'container',
    disabled_reason: null, order: 0,
    authority: { state: 'container', source: 'system.init.navigation.nav', key: `container:${businessRoot.key}` },
  },
  children: [],
};
const configOnlyModel = createCanonicalNavigationModel([emptyBusinessRoot, ...nav], authority);
assert.deepEqual(configOnlyModel.nodes.map(node => node.key), [businessRoot.key, 'root']);
const missingEmptyDeclaration = structuredClone(emptyBusinessRoot);
delete missingEmptyDeclaration.meta?.allow_empty_container;
const markedEmptyGroup = structuredClone(emptyBusinessRoot);
if (markedEmptyGroup.meta) markedEmptyGroup.meta.node_kind = 'navigation_group';
for (const empty of [missingEmptyDeclaration, markedEmptyGroup]) {
  assert.throws(() => createCanonicalNavigationModel([empty, ...nav], authority),
    (error) => error instanceof CanonicalNavigationError && error.code === 'CANONICAL_NAVIGATION_EMPTY_NODE');
}

const workbench = { ...businessRoot.children[0], key: 'group:workspace.home.workbench', label: '工作台', children: [declaredNode] };
businessRoot.children = [workbench];
const configurationRoot = { ...model.nodes[0], key: 'group:config', label: '产品配置' };
const original = [businessRoot, configurationRoot];
const projectMenu = { menu_xmlid: 'test.project', enablement_scope: 'business.menu.v1', label: '项目立项', sequence: 1,
  configured_enabled: true, effective_enabled: true, status_label: '已生效', actions: [] };
const catalog = [
  { center: { key: 'workspace.home.workbench', name: '工作台', sequence: 1 }, scenarios: [
    { row: { scene_key: 'workspace.home', name: '角色首页', scenario_sequence: 1 },
      placement: { menus: [], released_menu_count: 0 } },
  ] },
  { center: { key: 'construction.center.project', name: '项目中心', sequence: 2 }, scenarios: [
    { row: { scene_key: 'project.initiation', name: '项目立项与启用', scenario_sequence: 1 },
      placement: { menus: [projectMenu], released_menu_count: 1 } },
  ] },
];
const sidebar = addEnterpriseScenesToBusinessSidebar(original, catalog);
assert.equal(sidebar.length, 2, 'the catalog extends the existing business root without a parallel sidebar section');
assert.equal(sidebar[0].key, businessRoot.key);
assert.equal(sidebar[1], configurationRoot);
assert.deepEqual(sidebar[0].children.map(node => node.label), ['工作台', '项目中心']);
assert.equal(sidebar[0].children[0].children.length, 1, 'the authorized home entry is listed once');
assert.equal(sidebar[0].children[0].children[0], declaredNode);
const project = sidebar[0].children[1].children[0];
assert.deepEqual([project.label, project.state, project.menuId, project.actionId, project.route],
  ['项目立项与启用', 'disabled', null, null, null]);
assert.equal(project.source.meta?.badge_label, '待授权');
assert.deepEqual(project.parentChain.map(node => node.label), ['业务场景', '项目中心']);
assert.equal(original[0].children.length, 1, 'the canonical navigation stays intact');
assert.equal(filterCanonicalNavigationByText(sidebar, '项目立项')[0].children[0].children[0].state, 'disabled');
assert.equal(addEnterpriseScenesToBusinessSidebar(original, []), original);
const catalogOnly = addEnterpriseScenesToBusinessSidebar([configurationRoot], catalog);
assert.equal(catalogOnly[0].label, '业务场景');
assert.equal(catalogOnly[0].children[1].children[0].route, null);
assert.equal(addEnterpriseScenesToBusinessSidebar(configOnlyModel.nodes, catalog)[0].children.length, 2);
for (const [releasedCount, badge] of [[1, '暂无生效菜单'], [2, '暂无办理入口']] as const) {
  const inactive = {
    row: { ...catalog[1].scenarios[0].row },
    placement: {
      ...catalog[1].scenarios[0].placement,
      released_menu_count: releasedCount,
      menus: [{ ...projectMenu, configured_enabled: false, effective_enabled: false }],
    },
  };
  const result = addEnterpriseScenesToBusinessSidebar(original, [{ ...catalog[1], scenarios: [inactive] }]);
  assert.equal(result[0].children.find(node => node.label === '项目中心')?.children[0].source.meta?.badge_label, badge);
}

type PublishedScenario = {
  key: string; name: string; owner_center: string; owner_center_name: string; sequence: number;
  bindings: Array<{ menu_key: string; center_key: string; center_name: string }>;
};
const publishedSurface = JSON.parse(readFileSync('addons/smart_construction_core/data/scenario_product_surface.json', 'utf8')) as {
  scenarios: PublishedScenario[];
};
let crossCenterBindings = 0;
for (const scene of publishedSurface.scenarios) {
  for (const binding of scene.bindings.filter(item => item.center_key !== scene.owner_center)) {
    crossCenterBindings += 1;
    const operation = { ...leaf, source: { key: leaf.key } };
    const scenarioGroup = { ...workbench, key: `group:scenario.${binding.center_key}.${scene.key}`,
      label: scene.name, children: [operation] };
    const handlingCenter = { ...workbench, key: `group:${binding.center_key}`, label: binding.center_name, children: [scenarioGroup] };
    const authorizedNavigation = [{ ...businessRoot, children: [handlingCenter] }, configurationRoot];
    const placedCatalog = [{
      center: { key: binding.center_key, name: binding.center_name, sequence: 1 },
      scenarios: [{
        row: { scene_key: scene.key, name: scene.name, scenario_sequence: scene.sequence },
        placement: {
          released_menu_count: 1,
          menus: [{ ...projectMenu, menu_xmlid: binding.menu_key }],
        },
      }],
    }];
    const result = addEnterpriseScenesToBusinessSidebar(authorizedNavigation, placedCatalog);
    assert.deepEqual(result[0].children, [handlingCenter], binding.menu_key);
    assert.equal(result[0].children[0].children[0].children[0], operation, binding.menu_key);
    const blockedGroup = { ...scenarioGroup, children: [{ ...operation, state: 'disabled' as const }] };
    const blockedCenter = { ...handlingCenter, children: [blockedGroup] };
    assert.equal(addEnterpriseScenesToBusinessSidebar([{ ...businessRoot, children: [blockedCenter] }], placedCatalog)
      [0].children[0].children[0].source.meta?.badge_label, '待授权', binding.menu_key);
    const directOperation = { ...operation, source: { key: leaf.key, meta: { menu_xmlid: binding.menu_key } } };
    const directCenter = { ...handlingCenter, children: [directOperation] };
    assert.deepEqual(addEnterpriseScenesToBusinessSidebar([{ ...businessRoot, children: [directCenter] }], placedCatalog)
      [0].children, [directCenter], binding.menu_key);
  }
}
assert.equal(crossCenterBindings, 11);

const laborScene = publishedSurface.scenarios.find(scene => scene.key === 'resource.labor');
assert.ok(laborScene, 'published cross-center labor scenario must exist');
const laborBindings = [...new Map(
  laborScene.bindings.map(binding => [binding.center_key, binding]),
).values()];
const projectBinding = laborBindings.find(binding => binding.center_key === 'construction.center.project');
const supplyChainBinding = laborBindings.find(binding => binding.center_key === 'construction.center.supply_chain');
assert.ok(projectBinding);
assert.ok(supplyChainBinding);
const authorizedProjectOperation = {
  ...leaf,
  source: { key: leaf.key, meta: { menu_xmlid: projectBinding.menu_key } },
};
const projectScenarioGroup = {
  ...workbench,
  key: `group:scenario.${projectBinding.center_key}.${laborScene.key}`,
  label: laborScene.name,
  children: [authorizedProjectOperation],
};
const projectCenter = {
  ...workbench,
  key: `group:${projectBinding.center_key}`,
  label: projectBinding.center_name,
  children: [projectScenarioGroup],
};
const supplyChainCatalog = [{
  center: {
    key: supplyChainBinding.center_key,
    name: supplyChainBinding.center_name,
    sequence: 1,
  },
  scenarios: [{
    row: { scene_key: laborScene.key, name: laborScene.name, scenario_sequence: laborScene.sequence },
    placement: {
      released_menu_count: 1,
      menus: [{
        ...projectMenu,
        menu_xmlid: supplyChainBinding.menu_key,
      }],
    },
  }],
}];
const centerScopedResult = addEnterpriseScenesToBusinessSidebar(
  [{ ...businessRoot, children: [projectCenter] }, configurationRoot],
  supplyChainCatalog,
);
const supplyChainCenter = centerScopedResult[0].children.find(
  node => node.key === `group:${supplyChainBinding.center_key}`,
);
assert.ok(
  supplyChainCenter,
  'a scene authorized in another center must not suppress this center',
);
const missingLabor = supplyChainCenter.children.find(
  node => node.key === `group:scenario.${supplyChainBinding.center_key}.${laborScene.key}`,
);
assert.ok(missingLabor);
assert.equal(missingLabor.state, 'disabled');
assert.equal(missingLabor.source.meta?.badge_label, '待授权');

console.log('[canonical_navigation_model_test] PASS canonical routes and presentation-only enterprise scenes');
