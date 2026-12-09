import assert from 'node:assert/strict';
import test from 'node:test';
import './browser_globals_shim.ts';
import { createPinia, setActivePinia } from 'pinia';

function startupResponse() {
  return {
    product_version: '17.0.9',
    source_revision: 'a'.repeat(40),
    capabilities: [{
      key: 'system.init',
      label: 'System Init',
      state: 'READY',
      capability_state: 'allow',
      capability_state_reason: '',
      group_key: 'core',
      group_label: 'Core',
    }],
    capability_groups: [{
      key: 'core',
      label: 'Core',
      icon: 'settings',
      sequence: 1,
      capability_count: 1,
      state_counts: { READY: 1 },
      capability_state_counts: { allow: 1 },
      capabilities: [{ key: 'system.init', group_sequence: 1 }],
    }],
    contract_mode: 'user',
    default_route: { scene_key: 'workspace.home', route: '/', reason: 'workspace_home_default' },
    dictionary_data_meta: {},
    edition_runtime: {},
    ext_facts: {
      product: {
        license: { level: 'professional', tiers: ['professional'] },
        bundle: {
          name: 'construction',
          scenes: [],
          capabilities: [],
          recommended_roles: ['project_manager'],
          default_dashboard: 'workspace.home',
        },
      },
    },
    feature_flags: { scene_component_drivers_v1: true },
    init_meta: {
      effective_db: 'sc_dev_demo',
      effective_root_xmlid: 'smart_construction_core.menu_root',
    },
    intents: ['system.init'],
    nav_meta: {
      source: 'navigation_contract_compiler',
      scene_ready_contract: true,
    },
    navigation: {
      contract_version: '2.0.0',
      schema_version: '2.0.0',
      source: 'system_init.navigation',
      nav: [],
      route_authority: {
        contract_version: '2.0.0',
        schema_version: '2.0.0',
        source: 'delivery_engine.route_authority',
        principal_scope: { user_id: 7, company_id: 1, role_code: 'project_manager' },
        primary_actions: [],
        role_home_actions: [],
        contextual_actions: [],
        admin_actions: [],
        denied_actions: [],
        menu_containers: [],
      },
      scenario_surface: { ok: true, tree: { centers: [] } },
      integrity: {
        visible_action_count: 0,
        authorized_action_count: 0,
        missing_authority_count: 0,
      },
    },
    page_contracts: {
      pages: {
        home: {
          title: 'Workspace Home',
          subtitle: 'Governed startup page',
        },
      },
      error_states: {
        schema_version: '1.0.0',
        default_kind: 'not_found',
        states: [{
          kind: 'not_found',
          title: '未找到',
          message: '目标内容不存在',
          statuses: [404],
          reasons: ['NOT_FOUND'],
          action: { kind: 'none', label: '关闭' },
        }],
      },
    },
    record_context: {
      contract_version: '1.0.0',
      enabled: true,
      model: 'project.project',
      company_id: 1,
      company_name: 'Company 1',
      company_options: [{ company_id: 1, company_name: 'Company 1' }],
      operation_strategy: 'build',
      operation_strategy_label: '施工',
      operation_options: [{ operation_strategy: 'build', operation_strategy_label: '施工' }],
      selected: { id: 2, display_name: 'Project 2', company_id: 1 },
      options: [],
      request_context: { project_id: 2, company_id: 1 },
      selector: { intent: 'record.context.search', limit: 20 },
    },
    role_surface: {
      role_code: 'project_manager',
      role_label: '项目经理',
      landing_scene_key: 'workspace.home',
      landing_path: '/',
    },
    role_surface_map: {
      project_manager: { landing_scene_key: 'workspace.home' },
    },
    role_surface_provider_meta: {},
    scene_action_surface_strategy: {},
    scene_channel: 'stable',
    scene_contract_ref: 'stable/LATEST.json',
    scene_ready_contract: {
      contract_version: '2.0.0',
      schema_version: '2.0.0',
      scene_version: 'v1',
      active_scene_key: 'workspace.home',
      scenes: [{
        scene: { key: 'workspace.home', title: '工作台' },
        page: { route: '/' },
      }],
      meta: { scene_count: 1 },
    },
    scenes: [],
    user: { id: 7, name: 'Project Manager' },
    version: {
      contract_version: '2.0.0',
      schema_version: '1.0.0',
      scene_version: 'v1',
    },
    workspace_home: {
      schema_version: '1.0.0',
      risk: { level: 'low' },
      my_objects: [{ key: 'project.2', label: 'Project 2' }],
    },
    workspace_home_ref: {
      intent: 'workspace.home',
      scene_key: 'workspace.home',
      loaded: true,
    },
  };
}

function response(data: unknown): Response {
  return new Response(
    JSON.stringify({ ok: true, data, meta: {} }),
    { status: 200, headers: { 'content-type': 'application/json' } },
  );
}

test('system.init applies decoded nested contracts to Session state', async () => {
  setActivePinia(createPinia());
  const intents: string[] = [];
  globalThis.fetch = (async (_url: string, init: { body?: string }) => {
    const body = JSON.parse(String(init.body || '{}')) as { intent?: string };
    intents.push(String(body.intent || ''));
    if (body.intent === 'login') {
      return response({
        token: 'startup-token',
        session: { token: 'startup-token', db: 'sc_dev_demo' },
        bootstrap: { next_intent: 'system.init' },
        user: { id: 7, name: 'Project Manager' },
      });
    }
    if (body.intent === 'system.init') {
      return response(startupResponse());
    }
    throw new Error(`unexpected intent: ${body.intent}`);
  }) as typeof fetch;

  const { useSessionStore } = await import('../src/stores/session.ts');
  const session = useSessionStore();
  localStorage.clear();
  sessionStorage.clear();
  session.clearSession();
  await session.login('project-manager', 'password');
  session.initStatus = 'ready';
  await session.loadAppInit({ force: true, includeWorkspaceHome: true });

  assert.deepEqual(intents, ['login', 'system.init']);
  assert.equal(session.user?.id, 7);
  assert.deepEqual(session.capabilities, ['system.init']);
  assert.equal(session.capabilityCatalog['system.init']?.state, 'READY');
  assert.equal(session.capabilityGroups[0]?.key, 'core');
  assert.equal(session.roleSurface.role_code, 'project_manager');
  assert.deepEqual(session.roleSurfaceMap, {
    project_manager: { landing_scene_key: 'workspace.home' },
  });
  assert.equal(session.recordContext?.company_id, 1);
  assert.equal(session.sceneVersion, 'v1');
  assert.equal(session.defaultRoute?.scene_key, 'workspace.home');
  assert.equal(
    (session.initMeta?.nav_meta as Record<string, unknown> | undefined)?.source,
    'navigation_contract_compiler',
  );
  assert.equal(session.productVersion, '17.0.9');
  assert.equal(session.sourceRevision, 'a'.repeat(40));
  assert.equal(session.pageContracts.home?.title, 'Workspace Home');
  assert.equal(session.sceneReadyContract?.scenes?.[0]?.scene?.key, 'workspace.home');
  assert.equal(session.workspaceHomeRef?.loaded, true);
  assert.equal(session.workspaceHome?.risk?.level, 'low');
  assert.equal(session.productFacts.license?.level, 'professional');
  assert.equal(session.routeAuthority?.principal_scope.role_code, 'project_manager');
  assert.deepEqual(session.scenarioSurface?.centers, []);
  assert.equal(session.featureFlags.scene_component_drivers_v1, true);
});
