import { strict as assert } from 'node:assert';
import { resolveSceneRouteKey } from '../src/app/sceneEntryContract';

import {
  getSceneByKey,
  setSceneRegistry,
} from '../src/app/resolvers/sceneRegistry';
let cases = 0;
const equal: typeof assert.equal = (...args) => { cases += 1; assert.equal(...args); };

equal(
  resolveSceneRouteKey({
    params: { sceneKey: 'fixture.scene' },
    meta: {},
    query: { project_id: '130' },
  }),
  'fixture.scene',
  'the canonical Scene route keeps its identity in route params after query identity is stripped',
);
equal(
  resolveSceneRouteKey({
    params: {},
    meta: { sceneKey: 'configured.scene' },
    query: {},
  }),
  'configured.scene',
  'route meta is a valid Scene identity carrier',
);

setSceneRegistry([{
  key: 'custom.dashboard',
  label: 'Configured title',
  route: '/s/custom.dashboard',
  target: {
    intent: 'custom.entry',
    entry_intent: 'custom.override',
    model: 'test.item',
    view_xmlid: 'demo.view_custom_form',
    record_id_from: 'project_id',
  },
  layout: { kind: 'workspace', sidebar: 'fixed', header: 'full' },
}]);
const projected = getSceneByKey('custom.dashboard');
equal(projected?.label, 'Configured title');
equal(projected?.target.intent, 'custom.entry');
equal(projected?.target.entry_intent, 'custom.override');
equal(projected?.target.view_xmlid, 'demo.view_custom_form');
equal(projected?.target.record_id_from, 'project_id');
equal(projected?.route, '/p/custom.dashboard');
equal(getSceneByKey('fixture.missing'), null, 'no synthetic scene when absent from effective contract');

setSceneRegistry([{
  key: 'enterprise.department',
  label: '组织架构',
  route: '/s/enterprise.department',
  target: { route: '/s/enterprise.department', action_id: 804, menu_id: 427, model: 'hr.department' },
}, {
  key: 'custom.dashboard',
  label: 'Catalogue title',
  route: '/s/custom.dashboard',
  target: { route: '/s/custom.dashboard' },
  layout: { kind: 'workspace', sidebar: 'fixed', header: 'full' },
}, {
  key: 'custom.dashboard.refreshed',
  label: 'Refreshed title',
  route: '/s/custom.dashboard.refreshed',
  target: { intent: 'custom.refreshed' },
  layout: { kind: 'workspace', sidebar: 'fixed', header: 'full' },
}]);
equal(
  getSceneByKey('enterprise.department')?.target.action_id,
  804,
  'the released scene catalogue remains the navigation authority',
);
equal(getSceneByKey('custom.dashboard.refreshed')?.label, 'Refreshed title');
console.log(`[scene_entry_contract_test] PASS cases=${cases}`);
