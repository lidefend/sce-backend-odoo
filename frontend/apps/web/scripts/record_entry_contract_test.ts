import assert from 'node:assert/strict';
import {
  decodeFormalRecordEntry,
  normalizeModelWriteAuthority,
  normalizeRecordOpenIntent,
  recordEntryFromModelRights,
  resolveRecordOpenTarget,
} from '../src/app/runtime/recordEntryContract';
import { isContractGapError } from '../src/app/contract/contractGap';
import {
  contractAuthLevelDeniesAccess,
  contractAuthLevelGrantsEdit,
  contractAuthLevelGrantsRead,
  normalizeContractAuthLevel,
  requireContractAuthLevel,
} from '../src/app/contract/contractAuthLevel';
import {
  buildCanonicalSceneRouteTarget,
  buildEntryTargetRouteTarget,
  stripCanonicalSceneIdentityQuery,
} from '../src/app/routeQuery';
import { buildActionViewRowClickTarget } from '../src/app/runtime/actionViewInteractionRuntime';

function resolvedTarget(entry: Parameters<typeof resolveRecordOpenTarget>[0]) {
  return resolveRecordOpenTarget(entry);
}

function resolvedPage(entry: Parameters<typeof resolveRecordOpenTarget>[0]) {
  const target = resolvedTarget(entry);
  return target
    ? `${target.name}:${target.params.sceneKey}:${String(target.query.record_id)}:${String(target.query.render_profile)}`
    : undefined;
}

const canonicalSceneRoute = buildCanonicalSceneRouteTarget('projects.ledger', {
  scene: {
    label: 'Project ledger',
    target: { menu_id: 310, action_id: 506, default_order: 'write_date desc' },
  },
  query: {
    scene: 'projects.ledger',
    scene_key: 'projects.ledger',
    scene_label: 'Project ledger',
    search: 'active',
    menu_id: '999',
    action_id: '999',
  },
});
assert.equal(canonicalSceneRoute.name, 'page');
assert.equal(canonicalSceneRoute.params.sceneKey, 'projects.ledger');
assert.deepEqual(canonicalSceneRoute.query, {
  search: 'active',
  order: 'write_date desc',
});
assert.deepEqual(stripCanonicalSceneIdentityQuery({
  scene: 'projects.ledger',
  scene_key: 'projects.ledger',
  sceneKey: 'projects.ledger',
  scene_label: 'Project ledger',
  menu_id: 310,
}), { menu_id: 310 });

// A declared-but-illegal formal carrier must stop with a contract gap instead
// of being downgraded (T5).  assertGap proves the negative path is a real stop.
function assertGap(label: string, run: () => unknown) {
  let stopped = false;
  try {
    run();
  } catch (error) {
    stopped = isContractGapError(error);
  }
  assert.equal(stopped, true, `${label}: expected a ContractGapError stop`);
}

// The complete authority matrix lives here once.  Adapters only translate
// their carrier into RecordEntryContract and must not duplicate these rules.
assert.equal(resolvedPage({ model: 'x.model', recordId: 7, sceneKey: 'projects.ledger', entryIntent: 'open', modelWriteAuthority: true }), 'page:projects.ledger:7:edit');
assert.equal(resolvedPage({ model: 'x.model', recordId: 7, sceneKey: 'projects.ledger', entryIntent: 'handling', modelWriteAuthority: true }), 'page:projects.ledger:7:edit');
assert.equal(resolvedPage({ model: 'x.model', recordId: 7, sceneKey: 'projects.ledger', entryIntent: 'explicit_edit', modelWriteAuthority: true }), 'page:projects.ledger:7:edit');
assert.equal(resolvedPage({ model: 'x.model', recordId: 7, sceneKey: 'projects.ledger', entryIntent: 'explicit_readonly', modelWriteAuthority: true }), 'page:projects.ledger:7:readonly');
for (const intent of ['open', 'handling', 'explicit_edit'] as const) {
  assert.equal(resolvedPage({ model: 'x.model', recordId: 7, sceneKey: 'projects.ledger', entryIntent: intent, modelWriteAuthority: false }), 'page:projects.ledger:7:readonly');
  assert.equal(resolvedPage({ model: 'x.model', recordId: 7, sceneKey: 'projects.ledger', entryIntent: intent, modelWriteAuthority: null }), 'page:projects.ledger:7:readonly');
}
assertGap('record entry missing scene identity', () => resolveRecordOpenTarget({
  model: 'x.model', recordId: 7, entryIntent: 'open', modelWriteAuthority: true,
}));

assert.equal(normalizeModelWriteAuthority(true), true);
assert.equal(normalizeModelWriteAuthority(false), false);
assert.equal(normalizeModelWriteAuthority('true'), null);
assert.equal(normalizeModelWriteAuthority('edit'), null);
assert.equal(normalizeRecordOpenIntent('handling'), 'handling');
assert.equal(normalizeRecordOpenIntent('process'), null);

const formalHandling = decodeFormalRecordEntry({
  model: 'x.model', record_id: 7, entry_intent: 'handling', model_write_authority: true, action_id: 4, menu_id: 3,
});
assert.deepEqual(formalHandling, {
  model: 'x.model', recordId: 7, entryIntent: 'handling', modelWriteAuthority: true, actionId: 4, menuId: 3,
});
assert.equal(resolvedPage({ ...formalHandling!, sceneKey: 'projects.ledger' }), 'page:projects.ledger:7:edit');
// T5: an illegal declaration stops; it is never downgraded to read-only.
assertGap('formal non-boolean write authority', () => decodeFormalRecordEntry({
  model: 'x.model', record_id: 7, entry_intent: 'handling', model_write_authority: 'true',
}));
assertGap('formal illegal entry intent', () => decodeFormalRecordEntry({
  model: 'x.model', record_id: 7, entry_intent: 'process', model_write_authority: true,
}));
// T5: a write-implying intent without a declared write authority is a gap.
assertGap('formal missing write authority', () => decodeFormalRecordEntry({
  model: 'x.model', record_id: 7, entry_intent: 'handling',
}));
assertGap('formal missing write authority (open)', () => decodeFormalRecordEntry({
  model: 'x.model', record_id: 7, entry_intent: 'open',
}));
// T5: an explicit deny stays read-only and an explicit grant stays editable.
assert.equal(
  resolvedPage({ ...decodeFormalRecordEntry({ model: 'x.model', record_id: 7, entry_intent: 'handling', model_write_authority: false })!, sceneKey: 'projects.ledger' }),
  'page:projects.ledger:7:readonly',
);
assert.equal(
  resolvedPage({ ...decodeFormalRecordEntry({ model: 'x.model', record_id: 7, entry_intent: 'handling', model_write_authority: true })!, sceneKey: 'projects.ledger' }),
  'page:projects.ledger:7:edit',
);
// T5: a readonly intent does not require a write authority fact.
assert.equal(
  resolvedPage({ ...decodeFormalRecordEntry({ model: 'x.model', record_id: 7, entry_intent: 'explicit_readonly' })!, sceneKey: 'projects.ledger' }),
  'page:projects.ledger:7:readonly',
);

assert.equal(decodeFormalRecordEntry(undefined), null, 'absent formal carrier is not a navigation target');
const incompleteFormalEntries = [
  { model: 'x.model', record_id: 7 },
  { record_id: 7, entry_intent: 'explicit_readonly' },
  { model: 'x.model', entry_intent: 'explicit_readonly' },
  { model: {}, record_id: 7, entry_intent: 'explicit_readonly' },
  { model: 'x.model', record_id: '', entry_intent: 'explicit_readonly' },
  {}, null, [], 'legacy',
];
for (const entry of incompleteFormalEntries) {
  assertGap('declared incomplete/invalid formal carrier', () => decodeFormalRecordEntry(entry));
}
console.log('[OK] formal carrier structural boundary: 10 cases');
assert.equal(
  resolvedPage(recordEntryFromModelRights({ model: 'x.model', recordId: 7, sceneKey: 'projects.ledger', modelRights: { write: true } })),
  'page:projects.ledger:7:edit',
);
assert.equal(
  resolvedPage(recordEntryFromModelRights({ model: 'x.model', recordId: 7, sceneKey: 'projects.ledger', modelRights: { write: 'true' } })),
  'page:projects.ledger:7:readonly',
);
const editableRowTarget = buildActionViewRowClickTarget({
  sceneKey: 'projects.ledger', targetModel: 'x.model', rawId: 7, actionId: 4, menuId: 3, carryQuery: {}, editable: true,
})!;
assert.equal(editableRowTarget.name, 'page');
assert.equal(editableRowTarget.params.sceneKey, 'projects.ledger');
assert.equal(editableRowTarget.query.record_id, '7');
assert.equal(editableRowTarget.query.render_profile, 'edit');
const readonlyRowTarget = buildActionViewRowClickTarget({
  sceneKey: 'projects.ledger', targetModel: 'x.model', rawId: 7, actionId: 4, menuId: 3, carryQuery: {}, editable: false,
})!;
assert.equal(readonlyRowTarget.name, 'page');
assert.equal(readonlyRowTarget.params.sceneKey, 'projects.ledger');
assert.equal(readonlyRowTarget.query.record_id, '7');
assert.equal(readonlyRowTarget.query.render_profile, 'readonly');

// The compatibility carrier may preserve a legacy route, but a formal record
// envelope has higher authority and remains fail-closed when write is absent.
assert.equal(buildEntryTargetRouteTarget({
  type: 'compatibility',
  route: '/r/x.model/7',
  scene_key: 'projects.ledger',
  record_entry: { model: 'x.model', record_id: 7, entry_intent: 'handling', model_write_authority: true },
}, { actionId: 4, menuId: 3 }).params.sceneKey, 'projects.ledger');
const createContinuation = buildEntryTargetRouteTarget({
  type: 'compatibility',
  route: '/f/x.model/new',
  scene_key: 'projects.ledger',
  presentation: { title: 'Presentation-only title' },
  compatibility_refs: { model: 'x.model', action_id: 4, menu_id: 3 },
}, { query: { entry_title: 'stale title', context_raw: "{'default_request_id': 42}" } });
assert.equal(createContinuation.query.entry_title, undefined);
assert.equal(createContinuation.query.render_profile, 'create');
assert.equal(createContinuation.query.context_raw, "{'default_request_id': 42}");
assertGap('entry target missing write authority', () => buildEntryTargetRouteTarget({
  type: 'compatibility',
  route: '/r/x.model/7',
  record_entry: { model: 'x.model', record_id: 7, entry_intent: 'handling' },
}, { actionId: 4, menuId: 3 }));
assert.equal(buildEntryTargetRouteTarget({
  type: 'compatibility',
  route: '/r/x.model/7',
  scene_key: 'projects.ledger',
  record_entry: { model: 'x.model', record_id: 7, entry_intent: 'handling', model_write_authority: false },
}, { actionId: 4, menuId: 3 }).query.render_profile, 'readonly');
assertGap('entry target without scene identity', () => buildEntryTargetRouteTarget({
  type: 'compatibility',
  route: '/f/x.model/7',
}, { actionId: 4, menuId: 3 }));

// Scene resolution does not excuse an incomplete formal record entry.
assertGap('scene target with missing write declaration', () => buildEntryTargetRouteTarget({
  type: 'scene', scene_key: 'projects.ledger',
  record_entry: { model: 'x.model', record_id: 7, entry_intent: 'handling' },
}, {}));
assertGap('scene target with unknown opening intent', () => buildEntryTargetRouteTarget({
  type: 'scene', scene_key: 'projects.ledger',
  record_entry: { model: 'x.model', record_id: 7, entry_intent: 'process', model_write_authority: true },
}, {}));

const formalReadonlyScene = buildEntryTargetRouteTarget({
  type: 'scene', scene_key: 'projects.ledger',
  record_entry: { model: 'x.model', record_id: 7, entry_intent: 'explicit_readonly', model_write_authority: true },
}, { query: { record_id: 90, render_profile: 'edit' } });
assert.equal(formalReadonlyScene.query.record_id, 7);
assert.equal(formalReadonlyScene.query.render_profile, 'readonly');

// T5: the auth-level enum is declared once; none is an explicit deny and an
// undeclared/invalid level is a declaration gap, never merged into read/edit.
assert.equal(normalizeContractAuthLevel('ADMIN'), 'admin');
assert.equal(normalizeContractAuthLevel('read'), 'read');
assert.equal(normalizeContractAuthLevel('owner'), null);
assert.equal(normalizeContractAuthLevel(undefined), null);
assert.equal(contractAuthLevelGrantsRead('read'), true);
assert.equal(contractAuthLevelGrantsRead('edit'), true);
assert.equal(contractAuthLevelGrantsRead('admin'), true);
assert.equal(contractAuthLevelGrantsRead('none'), false);
assert.equal(contractAuthLevelGrantsRead(null), false);
assert.equal(contractAuthLevelGrantsEdit('edit'), true);
assert.equal(contractAuthLevelGrantsEdit('admin'), true);
assert.equal(contractAuthLevelGrantsEdit('read'), false);
assert.equal(contractAuthLevelDeniesAccess('none'), true);
assert.equal(contractAuthLevelDeniesAccess(null), false);
assert.equal(requireContractAuthLevel('edit', { missing: 'x', requiredDeclarationLayer: 'y' }), 'edit');
assertGap('requireContractAuthLevel invalid', () => requireContractAuthLevel('owner', {
  missing: 'statusContract.globalStatus.pageAuth', requiredDeclarationLayer: 'P0:smart_core',
}));

console.log('record_entry_contract_test: ok');
