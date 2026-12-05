import { strict as assert } from 'node:assert';
import {
  ownsSceneRoute,
  ownsSceneActivity,
  shouldHydrateSceneContent,
  resolveDeclaredSceneRecordId,
  resolveSceneRouteKey,
  resolveSceneRuntimeDiagnostic,
  resolveSceneContractEntryIntent,
} from '../src/app/sceneEntryContract';

import {
  getSceneByKey,
  mergeSceneRegistryFromSceneReadyContract,
  setSceneRegistry,
  setSceneRegistryFromSceneReadyContract,
} from '../src/app/resolvers/sceneRegistry';
let cases = 0;
const equal: typeof assert.equal = (...args) => { cases += 1; assert.equal(...args); };

// Native delegation explicitly declares that no scene blocks need hydration.
// Missing/unknown declarations retain the fetch path; they do not acquire the
// native-delegate exemption from an empty block array or a model name.
for (const hasContent of [false, true]) {
  equal(shouldHydrateSceneContent('native_delegate', hasContent), false);
}
for (const kind of ['designed_scene', 'registry', '', undefined, null, 'native_delegate_typo']) {
  equal(shouldHydrateSceneContent(kind, false), true);
  equal(shouldHydrateSceneContent(kind, true), false);
}

// The scene runtime owns exactly one route.
equal(ownsSceneRoute('scene'), true);
for (const foreign of ['scene-home', 'scene-my-work', 'business-config', 'action', 'record', '', null, undefined]) {
  equal(ownsSceneRoute(foreign), false, `foreign route must not be owned: ${String(foreign)}`);
}

// Two cached pages share route.name=scene; only the active instance may react.
const safety = { routeName: 'scene', active: true, instanceKey: 'scene:safety:all', currentKey: 'scene:safety:all' };
equal(ownsSceneActivity(safety), true);
equal(ownsSceneActivity({ ...safety, currentKey: 'scene:diary:all' }), false,
  'old scene must not hydrate or redirect the new scene before deactivation');
equal(ownsSceneActivity({ ...safety, active: false }), false,
  'late hydration cannot commit after deactivation');
equal(ownsSceneActivity({ ...safety, currentKey: 'scene:safety:record-context:24' }), false,
  'same scene under another record context belongs to a separate cache instance');
equal(ownsSceneActivity({ ...safety, routeName: 'record' }), false);
equal(ownsSceneActivity({ ...safety, instanceKey: '', currentKey: '' }), false);
equal(ownsSceneActivity({ ...safety, active: true }), true,
  'returning to the retained scene restores ownership');

const base = { declaredTarget: { intent: 'project.dashboard.enter' }, queryEntryIntent: undefined, querySceneIntent: undefined };

// A foreign route never yields a scene entry intent, even when it carries a
// business entry disposition value.
for (const businessDisposition of ['handling', 'query', 'analysis', 'config', 'master_data', 'source_fact']) {
  for (const foreign of ['business-config', 'action', 'record', 'scene-home']) {
    equal(
      resolveSceneContractEntryIntent({ ...base, routeName: foreign, queryEntryIntent: businessDisposition }),
      '',
      `business disposition leaked as a scene intent on ${foreign}: ${businessDisposition}`,
    );
  }
}

// The owned scene route still honours the scene entry intent.
equal(
  resolveSceneContractEntryIntent({ ...base, routeName: 'scene', queryEntryIntent: 'project.dashboard.enter' }),
  'project.dashboard.enter',
);
equal(
  resolveSceneContractEntryIntent({ ...base, routeName: 'scene', querySceneIntent: 'project.initiation.enter' }),
  'project.initiation.enter',
);
equal(
  resolveSceneContractEntryIntent({ ...base, routeName: 'scene', queryEntryIntent: 'project.dashboard.enter', querySceneIntent: 'ignored' }),
  'project.dashboard.enter',
);

// A scene without a query intent falls back to the declared contract intent only.
equal(resolveSceneContractEntryIntent({ ...base, routeName: 'scene' }), 'project.dashboard.enter');
equal(
  resolveSceneContractEntryIntent({ routeName: 'scene', declaredTarget: {}, queryEntryIntent: '', querySceneIntent: '   ' }),
  '',
);
equal(
  resolveSceneContractEntryIntent({ routeName: 'business-config', declaredTarget: base.declaredTarget, queryEntryIntent: '', querySceneIntent: '' }),
  '',
);
equal(
  resolveDeclaredSceneRecordId({
    recordIdFrom: 'project_id',
    query: { project_id: '130' },
  }),
  '130',
  'a declared contextual key supplies the record identity',
);
equal(
  resolveDeclaredSceneRecordId({
    recordIdFrom: 'project_id',
    query: { project_id: '130' },
    explicitRecordId: '42',
  }),
  '42',
  'the canonical record identity wins without consulting another key',
);
equal(
  resolveDeclaredSceneRecordId({
    recordIdFrom: '',
    query: { project_id: '130' },
  }),
  undefined,
  'an undeclared contextual key is never inferred from its name',
);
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

// Unknown/new scenes work without a frontend model or scene allowlist.
equal(resolveSceneContractEntryIntent({ ...base, routeName: 'scene', declaredTarget: { intent: 'custom.entry' } }), 'custom.entry');
equal(resolveSceneContractEntryIntent({ ...base, routeName: 'scene', declaredTarget: null }), '');
equal(resolveSceneContractEntryIntent({ ...base, routeName: 'scene', declaredTarget: { entry_intent: 'override.entry', intent: 'base.entry' } }), 'override.entry');

setSceneRegistryFromSceneReadyContract({ scenes: [{
  scene: { key: 'custom.dashboard', title: 'Configured title' },
  page: { route: '/s/custom.dashboard' },
  target: {
    intent: 'custom.entry',
    entry_intent: 'custom.override',
    model: 'test.item',
    view_xmlid: 'demo.view_custom_form',
    record_id_from: 'project_id',
  },
}] });
const projected = getSceneByKey('custom.dashboard');
equal(projected?.label, 'Configured title');
equal(projected?.target.intent, 'custom.entry');
equal(projected?.target.entry_intent, 'custom.override');
equal(projected?.target.view_xmlid, 'demo.view_custom_form');
equal(projected?.target.record_id_from, 'project_id');
equal(resolveSceneContractEntryIntent({ ...base, routeName: 'scene', declaredTarget: projected?.target }), 'custom.override');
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
}]);
mergeSceneRegistryFromSceneReadyContract({ scenes: [{
  scene: { key: 'custom.dashboard', title: 'Configured title' },
  page: { route: '/s/custom.dashboard' },
  target: { intent: 'custom.entry' },
}] });
equal(
  getSceneByKey('enterprise.department')?.target.action_id,
  804,
  'ready rows enrich, rather than replace, the released scene catalogue',
);
equal(getSceneByKey('custom.dashboard')?.label, 'Configured title', 'ready rows override the matching catalogue identity');
console.log(`[scene_entry_contract_test] PASS cases=${cases}`);

import { resolveSceneRuntimeFetchRequest } from '../src/app/sceneRuntimeFetchContract';
import { createReadonlyBlockLoader } from '../src/app/readonlyBlockRequest';
const declaredHint = { intent: 'custom.block.fetch', params: { block_key: 'first', project_context: { project_id: 7, allowed: [1, 2] }, filters: [['state', '=', 'done']] }, context: { company_id: 8, nested: { key: 'value' } } };
assert.deepEqual(resolveSceneRuntimeFetchRequest(declaredHint), declaredHint); cases += 1;
assert.deepEqual(resolveSceneRuntimeFetchRequest({ intent: 'custom.unlisted.fetch', params: { arbitrary: { nested: true } } }),
  { intent: 'custom.unlisted.fetch', params: { arbitrary: { nested: true } } }); cases += 1;
assert.deepEqual(resolveSceneRuntimeFetchRequest({ intent: 'custom.block.fetch', params: {}, project_id: 7, block_key: 'legacy' }),
  { intent: 'custom.block.fetch', params: {} }); cases += 1;
for (const hint of [null, [], {}, { intent: 7, params: {} }, { intent: 'fetch', params: [] }, { intent: 'fetch', params: {}, context: false }]) {
  equal(resolveSceneRuntimeFetchRequest(hint), null);
}
let published = 0;
const lifecycle = createReadonlyBlockLoader<number>({ reset() {}, success() { published += 1; }, error() {}, settled() {} });
let current!: () => boolean;
let resolvePending!: (value: number) => void;
const pending = lifecycle.load(isCurrent => { current = isCurrent; return new Promise(resolve => { resolvePending = resolve; }); });
equal(current(), true);
await lifecycle.load(null);
equal(current(), false);
resolvePending(1); await pending;
equal(published, 0);
console.log(`[scene_runtime_fetch_contract_test] PASS total_cases=${cases}`);

const defaultCopy = (_key: string, fallback: string) => fallback;
for (const runtime of [{}, { bridge_aligned: true }, { missing_required_count: 0, active_transition_count: 0 },
  { missing_required_count: true, active_transition_count: Infinity }, { bridge_aligned: 'false' }]) {
  equal(resolveSceneRuntimeDiagnostic(runtime, defaultCopy), '');
}
equal(resolveSceneRuntimeDiagnostic({ missing_required_count: 2 }, defaultCopy), '待补充事项：2');
equal(resolveSceneRuntimeDiagnostic({ active_transition_count: 3 }, defaultCopy), '可办理步骤：3');
equal(resolveSceneRuntimeDiagnostic({ bridge_aligned: false }, defaultCopy), '当前场景语义尚未完全对齐。');
equal(resolveSceneRuntimeDiagnostic({ semantic_bridge_aligned: false }, defaultCopy), '当前场景语义尚未完全对齐。');
equal(resolveSceneRuntimeDiagnostic({ bridge_aligned: true, semantic_bridge_aligned: false }, defaultCopy), '');
equal(resolveSceneRuntimeDiagnostic({ missing_required_count: 1, active_transition_count: 2, bridge_aligned: false }, defaultCopy), '待补充事项：1；可办理步骤：2；当前场景语义尚未完全对齐。');
equal(resolveSceneRuntimeDiagnostic({ active_transition_count: 1 }, () => 'Declared transition'), 'Declared transition：1');
console.log(`[scene_runtime_diagnostic_test] PASS diagnostic_cases=12 total_cases=${cases}`);


// Request lifecycle: a stalled or failed hydration cannot leave the scene waiting.
import { awaitSceneHydration } from '../src/app/sceneHydration';
const parent = new AbortController();
assert.equal(await awaitSceneHydration(async () => 'ready', parent.signal, 50), 'ready'); cases += 1;
const failure = new Error('backend rejected scene');
await assert.rejects(awaitSceneHydration(async () => { throw failure; }, parent.signal, 50),
  (error: unknown) => error === failure); cases += 1;
let transportSignal: AbortSignal | undefined;
await assert.rejects(awaitSceneHydration((signal) => {
  transportSignal = signal;
  return new Promise(() => {});
}, parent.signal, 5), (error: unknown) => error instanceof DOMException && error.name === 'TimeoutError'); cases += 1;
assert.equal(transportSignal?.aborted, true); cases += 1;
const cancelled = new AbortController();
const cancellation = awaitSceneHydration(() => new Promise(() => {}), cancelled.signal, 100);
cancelled.abort(new DOMException('Context changed', 'AbortError'));
await assert.rejects(cancellation, (error: unknown) => error instanceof DOMException && error.name === 'AbortError'); cases += 1;
let calledAfterAbort = false;
await assert.rejects(awaitSceneHydration(async () => { calledAfterAbort = true; }, cancelled.signal, 100)); cases += 1;
assert.equal(calledAfterAbort, false); cases += 1;
// A late response cannot change the settled failure, and a fresh retry can succeed.
let finishLate: (value: string) => void = () => {};
const late = awaitSceneHydration(() => new Promise<string>((resolve) => { finishLate = resolve; }), parent.signal, 5);
await assert.rejects(late); finishLate('obsolete'); cases += 1;
assert.equal(await awaitSceneHydration(async () => 'retry-ready', parent.signal, 50), 'retry-ready'); cases += 1;
console.log(`[scene_entry_hydration_test] PASS cases=${cases}`);
