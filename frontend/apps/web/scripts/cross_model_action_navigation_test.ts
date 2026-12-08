import assert from 'node:assert/strict';
import {
  actionResponseNavQuery,
  actionResponseRouteTarget,
} from '../src/pages/contractForm/actionContract';
import { buildContractActionRouteTarget } from '../src/app/runtime/actionViewContractActionRuntime';
import { useActionResponseNavigation } from '../src/pages/contractForm/useActionResponseNavigation';
import { buildContractFormPageIdentity } from '../src/app/pageIdentityAdapters';
import { resolveProductPageIdentity } from '../src/app/pageIdentity';
import { consumeButtonNavigationAuthority } from '../src/app/buttonNavigationAuthority';
import { preserveSceneIdentityQuery } from '../src/app/navigationIdentityContinuity';
import { resolveActionViewSceneKey } from '../src/app/action_runtime/useActionViewSceneIdentityRuntime';

const sourceQuery = {
  menu_id: '501',
  action_id: '502',
  view_id: '503',
  entry_title: 'Create source document',
  search: 'source search',
  field_filter: JSON.stringify({
    identity: 'name@/search[1]/field[1]',
    field: 'name',
    label: '名称 source',
    type: 'char',
    relation: '',
    operator: 'ilike',
    value: 'source',
  }),
  group_by: 'state',
  list_offset: '20',
  entry_context: JSON.stringify({ section: 'source', source: 'workspace' }),
  domain_raw: "[('source_id','=',7)]",
  context_raw: "{'source_model': True}",
  hud: '1',
};

assert.equal(
  resolveActionViewSceneKey({
    query: { scene_key: 'entry.smart_construction_core.action_sc_organization_department' },
  }),
  'entry.smart_construction_core.action_sc_organization_department',
  'ActionView consumes the scene identity carried by an /a route query',
);
assert.equal(
  resolveActionViewSceneKey({
    query: { scene_key: 'query.scene' },
    paramKey: 'path.scene',
  }),
  'path.scene',
  'a registered scene path identity remains authoritative over a query hint',
);
assert.equal(
  resolveActionViewSceneKey({
    query: { scene_key: ['query.scene', 'ignored.scene'] },
    contractKey: 'stale.contract.scene',
    actionKey: 'stale.action.scene',
  }),
  'query.scene',
  'the declared /a route Scene is not overridden by stale contract or action metadata',
);
assert.equal(
  resolveActionViewSceneKey({
    metaKey: 'route.meta.scene',
    paramKey: 'path.scene',
    query: { scene_key: 'query.scene' },
  }),
  'route.meta.scene',
  'the route meta Scene remains authoritative for a route that declares it',
);
assert.equal(
  resolveActionViewSceneKey({
    query: {},
  }),
  '',
  'ActionView never invents a Scene when no declared identity exists',
);

const continuityQuery = preserveSceneIdentityQuery({
  routeName: 'model-form',
  query: { action_id: '965' },
  currentSceneKey: 'config.enterprise_initialization',
});
assert.equal(
  continuityQuery?.scene_key,
  'config.enterprise_initialization',
  'the router continuity guard carries the current Scene into record routes',
);
assert.equal(
  preserveSceneIdentityQuery({
    routeName: 'model-form',
    query: { scene_key: 'declared.scene' },
    currentSceneKey: 'other.scene',
  }),
  null,
  'an explicitly declared target Scene is never overwritten',
);
assert.equal(
  preserveSceneIdentityQuery({
    routeName: 'release-operator',
    query: {},
    currentSceneKey: 'config.enterprise_initialization',
  }),
  null,
  'the continuity guard is limited to Action and record routes',
);

const crossModelResult = {
  action_id: 626,
  context_raw: "{'default_source_id': 7}",
  entry_target: {
    type: 'compatibility',
    route: '/f/x.target/new',
    scene_key: 'entry.runtime.menu_627_action_626',
    presentation: {
      title: 'Create target settlement',
      title_authority: 'odoo_action_result',
    },
    compatibility_refs: {
      model: 'x.target',
      action_id: 626,
      menu_id: 627,
    },
  },
};

const crossModelQuery = actionResponseNavQuery(sourceQuery, crossModelResult, undefined, {
  currentModel: 'x.source',
  sceneKey: 'config.enterprise_initialization',
});
assert.equal(crossModelQuery.hud, '1', 'shell diagnostics may cross a model boundary');
assert.equal(crossModelQuery.action_id, 626, 'backend target action replaces the source action');
assert.equal(crossModelQuery.menu_id, 627, 'backend target menu replaces the source menu');
assert.equal(crossModelQuery.context_raw, crossModelResult.context_raw, 'backend target context stays authoritative and opaque');
assert.equal(crossModelQuery.scene_key, 'entry.runtime.menu_627_action_626', 'the returned native target provides the Scene identity');
for (const key of [
  'search',
  'field_filter',
  'group_by',
  'list_offset',
  'domain_raw',
  'view_id',
  'entry_context',
  'entry_title',
]) {
  assert.equal(crossModelQuery[key], undefined, `cross-model navigation clears source-scoped ${key}`);
}

const sameModelQuery = actionResponseNavQuery(sourceQuery, {
  action_id: 700,
  entry_target: {
    type: 'compatibility',
    compatibility_refs: { model: 'x.source', action_id: 700 },
  },
}, undefined, { currentModel: 'x.source' });
assert.equal(sameModelQuery.search, 'source search', 'same-model actions retain collection context');
assert.equal(sameModelQuery.field_filter, sourceQuery.field_filter, 'same-model actions retain field-query context');
assert.equal(sameModelQuery.entry_context, sourceQuery.entry_context, 'same-model actions retain validated workspace context');
assert.equal(sameModelQuery.entry_title, undefined, 'presentation titles never persist in the address bar');

const sameModelActionViewTarget = buildContractActionRouteTarget({
  nextActionId: 700,
  entryTarget: {
    type: 'compatibility',
    route: '/a/700',
    compatibility_refs: { model: 'x.source', action_id: 700, menu_id: 701 },
  },
  carryQuery: sourceQuery,
  responseQuery: null,
  currentModel: 'x.source',
  menuId: 501,
  keepSceneRoute: false,
  routePath: '/a/502',
});
assert.equal(sameModelActionViewTarget.query.menu_id, 701, 'an explicit backend target menu wins even within the same model');

const unknownModelQuery = actionResponseNavQuery(sourceQuery, { action_id: 701 }, undefined, {
  currentModel: 'x.source',
});
assert.deepEqual(unknownModelQuery, {
  action_id: 701,
  hud: '1',
  search: sourceQuery.search,
  field_filter: sourceQuery.field_filter,
  group_by: sourceQuery.group_by,
  list_offset: sourceQuery.list_offset,
  entry_context: sourceQuery.entry_context,
}, 'an unknown target model does not guess a model boundary');

const explicitRouteTarget = actionResponseRouteTarget(sourceQuery, {
  path: '/f/x.target/new',
  query: {
    context_raw: "{'target_query_wins': True}",
  },
}, crossModelResult, undefined, { currentModel: 'x.source' });
assert.equal(explicitRouteTarget.query.context_raw, "{'target_query_wins': True}", 'explicit target query wins over response and carry state');

const actionViewTarget = buildContractActionRouteTarget({
  nextActionId: 626,
  entryTarget: crossModelResult.entry_target,
  carryQuery: sourceQuery,
  responseQuery: { context_raw: crossModelResult.context_raw },
  currentModel: 'x.source',
  menuId: 501,
  keepSceneRoute: false,
  routePath: '/a/502',
});
assert.equal(actionViewTarget.query.menu_id, 627, 'collection actions use the backend target menu across models');
assert.equal(actionViewTarget.query.action_id, 626, 'collection actions use the backend target action');
assert.equal(actionViewTarget.query.search, undefined, 'collection actions do not leak source list state');
assert.equal(actionViewTarget.query.context_raw, crossModelResult.context_raw, 'collection actions preserve response context');

const pushedTargets: Array<Record<string, unknown>> = [];
const navigation = useActionResponseNavigation({
  router: {
    currentRoute: { value: { fullPath: '/r/x.source/7?action_id=502' } },
    resolve: () => ({ fullPath: '/f/x.target/new?action_id=626' }),
    push: async (target: unknown) => {
      pushedTargets.push(target as Record<string, unknown>);
    },
  } as never,
  currentQuery: () => sourceQuery,
  currentModel: () => 'x.source',
  sceneKey: () => 'config.enterprise_initialization',
});
assert.equal(await navigation.navigateActionResponseResult(crossModelResult), true, 'the real form navigation runtime accepts the backend target');
assert.equal(pushedTargets.length, 1, 'the real form navigation runtime performs one navigation');
const pushed = pushedTargets[0];
assert.equal(pushed.path, '/f/x.target/new', 'the backend target route is preserved');
const pushedQuery = pushed.query as Record<string, unknown>;
assert.equal(pushedQuery.action_id, 626, 'the real navigation route uses the target action');
assert.equal(pushedQuery.menu_id, 627, 'the real navigation route uses the target menu');
assert.equal(pushedQuery.context_raw, crossModelResult.context_raw, 'the real navigation route preserves backend context');
assert.equal(pushedQuery.scene_key, 'entry.runtime.menu_627_action_626', 'the real navigation route preserves the returned native target Scene identity');
assert.equal(pushedQuery.entry_title, undefined, 'the normalized target does not carry a presentation title');

const targetPageIdentity = resolveProductPageIdentity(buildContractFormPageIdentity({
  action: { name: 'Persisted target action' },
  authoritativeActionName: 'Create target settlement',
  contract: { head: { title: 'Target product contract' } },
  formData: {},
  isCreate: true,
  isEdit: false,
  modelName: 'x.target',
  recordMissing: false,
  renderError: false,
  status: 'ready',
}));
assert.equal(targetPageIdentity.title, '新建Create target settlement', 'create identity consumes the authoritative action name without a URL title');

const directCreatePageIdentity = resolveProductPageIdentity(buildContractFormPageIdentity({
  action: { name: '新项目立项', model_label: '项目立项' },
  authoritativeActionName: '项目立项',
  contract: {},
  formData: {},
  isCreate: true,
  isEdit: false,
  modelName: 'project.project',
  recordMissing: false,
  renderError: false,
  status: 'ready',
}));
assert.equal(directCreatePageIdentity.title, '新建项目立项', 'direct create identity prefers the authoritative backend action name over a create-oriented menu label');

const rawOnlyTargets: Array<Record<string, unknown>> = [];
const rawOnlyNavigation = useActionResponseNavigation({
  router: {
    currentRoute: { value: { fullPath: '/r/x.source/7?action_id=502' } },
    resolve: () => ({ fullPath: '/f/x.target/new?action_id=626' }),
    push: async (target: unknown) => { rawOnlyTargets.push(target as Record<string, unknown>); },
  } as never,
  currentQuery: () => sourceQuery,
  currentModel: () => 'x.source',
});
assert.equal(await rawOnlyNavigation.navigateActionResponseResult({
  raw_action: {
    id: 626,
    res_model: 'x.target',
    entry_target: crossModelResult.entry_target,
  },
}), true, 'a normalized raw action remains a backend navigation authority');

const windowActionTargets: Array<Record<string, unknown>> = [];
const windowActionNavigation = useActionResponseNavigation({
  router: {
    currentRoute: { value: { fullPath: '/r/x.source/7?action_id=502' } },
    resolve: () => ({ fullPath: '/a/628?action_id=628' }),
    push: async (target: unknown) => { windowActionTargets.push(target as Record<string, unknown>); },
  } as never,
  currentQuery: () => sourceQuery,
  currentModel: () => 'x.source',
});
assert.equal(await windowActionNavigation.navigateActionResponseResult({
  type: 'refresh',
  window_action_id: 628,
  raw_action: {
    id: 628,
    type: 'ir.actions.act_window',
    entry_target: {
      type: 'compatibility',
      route: '/a/628',
      compatibility_refs: { action_id: 628, menu_id: 627 },
    },
  },
  entry_target: {
    type: 'compatibility',
    route: '/a/628',
    compatibility_refs: { action_id: 628, menu_id: 627 },
  },
}), true, 'a window-action result grants navigation from window_action_id');
assert.equal(
  consumeButtonNavigationAuthority(628, '/a/628?action_id=628'),
  true,
  'the granted action identity reaches the router guard',
);

console.log('cross-model action navigation tests passed');
