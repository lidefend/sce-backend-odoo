import assert from 'node:assert/strict';
import test from 'node:test';
import { isContractGapError } from '../src/app/contract/contractGap.ts';
import { decodeSystemInitResponse } from '../src/app/systemInitContract.ts';

function basePayload() {
  return {
    product_version: '17.0.0',
    source_revision: 'a'.repeat(40),
    capabilities: [{ key: 'system.init', state: 'READY', capability_state: 'allow' }],
    capability_groups: [],
    contract_mode: 'user',
    default_route: { scene_key: 'workspace.home', route: '/' },
    dictionary_data_meta: {},
    edition_runtime: {},
    ext_facts: {},
    feature_flags: {},
    init_meta: {},
    intents: ['system.init'],
    nav_meta: {},
    navigation: {
      contract_version: '2.0.0',
      schema_version: '2.0.0',
      source: 'system_init.navigation',
      nav: [],
      route_authority: {
        contract_version: '2.0.0',
        schema_version: '2.0.0',
        source: 'delivery_engine.route_authority',
        principal_scope: { user_id: 1, company_id: 1, role_code: 'system_admin' },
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
    page_contracts: {},
    record_context: { company_id: 1 },
    role_surface: { role_code: 'system_admin' },
    role_surface_map: {},
    role_surface_provider_meta: {},
    scene_action_surface_strategy: {},
    scene_channel: 'stable',
    scene_contract_ref: 'stable/LATEST.json',
    scene_ready_contract: {},
    scenes: [],
    user: { id: 1, name: 'Administrator' },
    version: {
      contract_version: '2.0.0',
      schema_version: '1.0.0',
      scene_version: 'v1',
    },
    workspace_home_ref: { loaded: false },
  };
}

function assertGap(run: () => unknown) {
  assert.throws(run, (error: unknown) => isContractGapError(error));
}

test('accepts the complete user/boot envelope', () => {
  const result = decodeSystemInitResponse(basePayload());
  assert.equal(result.version.scene_version, 'v1');
  assert.deepEqual(result.navigation.scenario_surface.tree.centers, []);
});

test('rejects missing required fields', () => {
  const payload = basePayload();
  delete (payload as Record<string, unknown>).page_contracts;
  assertGap(() => decodeSystemInitResponse(payload));
});

test('rejects unknown top-level fields', () => {
  const payload = { ...basePayload(), legacy_scene_version: 'v1' };
  assertGap(() => decodeSystemInitResponse(payload));
});

test('rejects malformed capability rows before session application', () => {
  const payload = { ...basePayload(), capabilities: ['system.init'] };
  assertGap(() => decodeSystemInitResponse(payload));
});

test('rejects HUD carriers in user mode', () => {
  const payload = { ...basePayload(), hud: { trace_id: 'trace' } };
  assertGap(() => decodeSystemInitResponse(payload));
});

test('requires complete HUD carriers in HUD mode', () => {
  const payload = { ...basePayload(), contract_mode: 'hud' };
  assertGap(() => decodeSystemInitResponse(payload));
});

test('accepts complete HUD carriers', () => {
  const payload = {
    ...basePayload(),
    contract_mode: 'hud',
    hud: { trace_id: 'trace' },
    scene_diagnostics: {},
    scene_channel_selector: 'env',
    scene_channel_source_ref: 'SCENE_CHANNEL',
  };
  assert.equal(decodeSystemInitResponse(payload).contract_mode, 'hud');
});

test('accepts combined HUD and debug carriers', () => {
  const payload = {
    ...basePayload(),
    contract_mode: 'hud',
    hud: { trace_id: 'trace' },
    scene_diagnostics: {},
    scene_channel_selector: 'env',
    scene_channel_source_ref: 'SCENE_CHANNEL',
    startup_inspect: { scene_governance: {} },
  };
  const result = decodeSystemInitResponse(payload);
  assert.equal(result.contract_mode, 'hud');
  assert.deepEqual(result.startup_inspect?.scene_governance, {});
});

test('requires debug scene governance at its declared nested path', () => {
  const payload = { ...basePayload(), startup_inspect: {} };
  assertGap(() => decodeSystemInitResponse(payload));
  const valid = decodeSystemInitResponse({ ...basePayload(), startup_inspect: { scene_governance: {} } });
  assert.deepEqual(valid.startup_inspect?.scene_governance, {});
});

test('rejects principal-mismatched route authority', () => {
  const payload = basePayload();
  payload.navigation.route_authority.principal_scope.company_id = 2;
  assertGap(() => decodeSystemInitResponse(payload));
});

test('rejects a non-authoritative route authority source', () => {
  const payload = basePayload();
  (payload.navigation.route_authority as { source: string }).source = 'other';
  assertGap(() => decodeSystemInitResponse(payload));
});

test('requires every route-authority bucket to be an explicit array', () => {
  const buckets = [
    'primary_actions',
    'role_home_actions',
    'contextual_actions',
    'admin_actions',
    'denied_actions',
    'menu_containers',
  ] as const;
  for (const bucket of buckets) {
    const missing = basePayload();
    delete (missing.navigation.route_authority as Record<string, unknown>)[bucket];
    assertGap(() => decodeSystemInitResponse(missing));

    const nullable = basePayload();
    (nullable.navigation.route_authority as Record<string, unknown>)[bucket] = null;
    assertGap(() => decodeSystemInitResponse(nullable));

    const wrongType = basePayload();
    (wrongType.navigation.route_authority as Record<string, unknown>)[bucket] = {};
    assertGap(() => decodeSystemInitResponse(wrongType));

    const empty = basePayload();
    (empty.navigation.route_authority as Record<string, unknown>)[bucket] = [];
    assert.doesNotThrow(() => decodeSystemInitResponse(empty));
  }
});

test('rejects invalid nested page orchestration before state consumption', () => {
  const payload = {
    ...basePayload(),
    page_contracts: {
      pages: {
        home: {
          page_orchestration: {
            contract_version: '9.9.9',
            schema_version: '9.9.9',
          },
        },
      },
    },
  };
  assertGap(() => decodeSystemInitResponse(payload));
});

test('rejects an invalid Scene-ready collection before registry publication', () => {
  const payload = {
    ...basePayload(),
    scene_ready_contract: { scenes: 'not-an-array' },
  };
  assertGap(() => decodeSystemInitResponse(payload));
});

test('rejects Scene-ready rows without a Scene identity', () => {
  const payload = {
    ...basePayload(),
    scene_ready_contract: { scenes: [{ scene: {} }] },
  };
  assertGap(() => decodeSystemInitResponse(payload));
});

test('rejects duplicate Scene-ready identities before registry merge', () => {
  const payload = {
    ...basePayload(),
    scene_ready_contract: {
      scenes: [
        { scene: { key: 'workspace.home' } },
        { page: { scene_key: 'workspace.home' } },
      ],
    },
  };
  assertGap(() => decodeSystemInitResponse(payload));
});

test('rejects conflicting Scene-ready identities in one row', () => {
  const payload = {
    ...basePayload(),
    scene_ready_contract: {
      scenes: [{
        scene: { key: 'project.dashboard' },
        page: { scene_key: 'finance.ledger' },
      }],
    },
  };
  assertGap(() => decodeSystemInitResponse(payload));
});

test('rejects duplicate identities from scalar and dual identity rows', () => {
  const payload = {
    ...basePayload(),
    scene_ready_contract: {
      scenes: [
        { page: { scene_key: 'project.dashboard' } },
        {
          scene: { key: 'project.dashboard' },
          page: { scene_key: 'project.dashboard' },
        },
      ],
    },
  };
  assertGap(() => decodeSystemInitResponse(payload));
});

test('rejects inconsistent Scene-ready count metadata', () => {
  const payload = {
    ...basePayload(),
    scene_ready_contract: {
      scenes: [{ scene: { key: 'workspace.home' } }],
      meta: { scene_count: 2 },
    },
  };
  assertGap(() => decodeSystemInitResponse(payload));
});

test('rejects nonzero Scene count metadata without a Scene collection', () => {
  const payload = {
    ...basePayload(),
    scene_ready_contract: { meta: { scene_count: 1 } },
  };
  assertGap(() => decodeSystemInitResponse(payload));
});

test('rejects an active Scene key outside the Scene-ready collection', () => {
  const payload = {
    ...basePayload(),
    scene_ready_contract: {
      active_scene_key: 'project.dashboard',
      scenes: [{ page: { scene_key: 'workspace.home' } }],
    },
  };
  assertGap(() => decodeSystemInitResponse(payload));
});

test('rejects an active Scene key without a Scene collection', () => {
  const payload = {
    ...basePayload(),
    scene_ready_contract: { active_scene_key: 'workspace.home' },
  };
  assertGap(() => decodeSystemInitResponse(payload));
});

test('accepts consistent Scene-ready identity and count metadata', () => {
  const payload = {
    ...basePayload(),
    scene_ready_contract: {
      active_scene_key: 'workspace.home',
      scenes: [{
        scene: { key: 'workspace.home' },
        page: { scene_key: 'workspace.home' },
      }],
      meta: { scene_count: 1 },
    },
  };
  const result = decodeSystemInitResponse(payload);
  const ready = result.scene_ready_contract as {
    active_scene_key?: string;
    meta?: { scene_count?: number };
  };
  assert.equal(ready.active_scene_key, 'workspace.home');
  assert.equal(ready.meta?.scene_count, 1);
});

test('predecodes record context and accepts the HUD scenario nav mirror', () => {
  const payload = basePayload();
  payload.contract_mode = 'hud';
  Object.assign(payload, {
    hud: { trace_id: 'trace' },
    scene_diagnostics: {},
    scene_channel_selector: 'env',
    scene_channel_source_ref: 'SCENE_CHANNEL',
  });
  payload.record_context = {
    company_id: 1,
    selector: { limit: 20 },
  } as typeof payload.record_context;
  payload.navigation.scenario_surface = {
    ...payload.navigation.scenario_surface,
    nav: [{ scene_key: 'workspace.home' }],
  };
  const result = decodeSystemInitResponse(payload);
  assert.equal(result.record_context?.company_id, 1);
  assert.deepEqual(result.navigation.scenario_surface?.nav, [{ scene_key: 'workspace.home' }]);
});

test('rejects malformed delivered Scenario Surface values', () => {
  for (const scenarioSurface of (
    [
      { ok: true },
      { ok: false, tree: { centers: [] } },
      { ok: true, tree: { centers: null } },
    ] as const
  )) {
    const payload = basePayload();
    (payload.navigation as Record<string, unknown>).scenario_surface = scenarioSurface;
    assertGap(() => decodeSystemInitResponse(payload));
  }
});
