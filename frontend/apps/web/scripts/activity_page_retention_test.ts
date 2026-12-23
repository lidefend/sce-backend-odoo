import assert from 'node:assert/strict';
import { isActionPageIdentityOwner } from '../src/app/runtime/actionViewRouteRuntime';
import { createPageIdentityCoordinator } from '../src/app/pageIdentityCoordinator';
import {
  activityPageBelongsToCompany,
  activityPageTitleTargetKeys,
  isSupersededEntryActionActivityPage,
  normalizeRetainedActivityPageIdentity,
  reconcileRestoredActivityPages,
  retainIndependentActivityPages,
  shareActivityPageTitleScope,
  trimRetainedActivityPages,
  type RetainedActivityPageLike,
} from '../src/app/activityPageRetention';
import {
  advanceActivityPageCacheEpoch,
  resolveActivityRouteKey,
  scopedActivityTitle,
} from '../src/app/activityPageCacheIdentity';
import {
  resolveBusinessActivityTitle,
  shouldDeferActivityPageTitle,
} from '../src/app/activityPageTitle';

function createPage(overrides: Partial<RetainedActivityPageLike> = {}): RetainedActivityPageLike {
  return {
    key: 'new:project.project:first',
    kind: 'record_form',
    model: 'project.project',
    menu_id: 378,
    record_id: 'new',
    record_context: { company_id: 1, selected: null },
    dirty: false,
    ...overrides,
  };
}

const previous = createPage();
const incoming = createPage({ key: 'new:project.project:second', action_id: 722 });
const otherModelLoading = createPage({
  key: 'record:payment.request:157',
  kind: 'record_form',
  model: 'payment.request',
  menu_id: 558,
  action_id: 807,
  record_id: '157',
});

assert.notEqual(previous.key, incoming.key, 'different activity instances remain independently addressable');
assert.deepEqual(
  retainIndependentActivityPages([previous, otherModelLoading], incoming, false).map((page) => page.key),
  [previous.key, otherModelLoading.key],
  'same-carrier instances and pages from other models remain available',
);

const entryAction = createPage({
  key: 'action:722:menu:378',
  kind: 'menu_action',
  record_id: undefined,
});
assert.equal(isSupersededEntryActionActivityPage(entryAction, incoming), true);
assert.equal(isSupersededEntryActionActivityPage({ ...entryAction, menu_id: 379 }, incoming), false);
assert.equal(isSupersededEntryActionActivityPage({ ...entryAction, dirty: true }, incoming), false);
assert.equal(isSupersededEntryActionActivityPage({
  ...entryAction,
  record_context: { company_id: 1, selected: { id: 88 } },
}, incoming), true, 'a clean carrier is superseded even when it was cached under an older record context');
assert.deepEqual(
  retainIndependentActivityPages([entryAction, previous], incoming, true).map((page) => page.key),
  [previous.key],
  'only the entry action intermediate is removed when the form replaces it',
);
assert.equal(activityPageBelongsToCompany(previous, 1), true, 'matching company activity is visible');
assert.equal(activityPageBelongsToCompany(previous, 2), false, 'other-company activity is hidden');
assert.equal(
  activityPageBelongsToCompany(createPage({ record_context: null }), 1),
  false,
  'activity without company ownership is not attributed to the current company',
);
assert.equal(activityPageBelongsToCompany(previous, 0), false, 'missing current company exposes no cached activity');

console.log('[activity_page_retention_test] PASS cases=11');

const legacyEntryAction = normalizeRetainedActivityPageIdentity(createPage({
  key: 'legacy:action',
  route: '/a/722?menu_id=378',
  kind: 'custom',
  model: undefined,
  action_id: undefined,
  menu_id: undefined,
  record_id: undefined,
}));
const legacyCreateForm = normalizeRetainedActivityPageIdentity(createPage({
  key: 'legacy:form',
  route: '/f/project.project/new?menu_id=378&action_id=722',
  kind: 'custom',
  model: undefined,
  action_id: undefined,
  menu_id: undefined,
  record_id: undefined,
}));
assert.ok(legacyEntryAction);
assert.ok(legacyCreateForm);
assert.equal(normalizeRetainedActivityPageIdentity(createPage({ route: '/f/project.project/%E0%A4' })), null);
assert.deepEqual(
  {
    kind: legacyEntryAction.kind,
    action_id: legacyEntryAction.action_id,
    menu_id: legacyEntryAction.menu_id,
  },
  { kind: 'menu_action', action_id: 722, menu_id: 378 },
  'legacy action history derives its governed carrier identity from the saved route',
);
assert.deepEqual(
  {
    kind: legacyCreateForm.kind,
    model: legacyCreateForm.model,
    record_id: legacyCreateForm.record_id,
    action_id: legacyCreateForm.action_id,
    menu_id: legacyCreateForm.menu_id,
  },
  { kind: 'record_form', model: 'project.project', record_id: 'new', action_id: 722, menu_id: 378 },
  'legacy form history derives its formal page identity from the saved route',
);

assert.deepEqual(
  reconcileRestoredActivityPages([entryAction, previous, otherModelLoading]).map((page) => page.key),
  [previous.key, otherModelLoading.key],
  'restored history removes an entry action already replaced by its formal create form',
);
assert.deepEqual(
  reconcileRestoredActivityPages([legacyEntryAction, legacyCreateForm]).map((page) => page.key),
  [legacyCreateForm.key],
  'route-normalized history removes the legacy intermediate carrier',
);
assert.equal(shareActivityPageTitleScope(previous, incoming), true);
assert.equal(shareActivityPageTitleScope(previous, otherModelLoading), false);
assert.equal(
  shareActivityPageTitleScope(previous, createPage({ key: 'new:project.project:third', menu_id: 379 })),
  false,
);
assert.deepEqual(
  [...activityPageTitleTargetKeys([previous, incoming, otherModelLoading], incoming.key)],
  [previous.key, incoming.key],
  'published create-form titles update every instance in the same business scope only',
);

console.log('[activity_page_restore_reconciliation_test] PASS cases=11');

const capacityPages = Array.from({ length: 7 }, (_, index) => createPage({
  key: `page:${index + 1}`,
  dirty: index === 0,
  last_active_at: index + 1,
}));
assert.deepEqual(
  trimRetainedActivityPages(capacityPages, 'page:7', 6).map((page) => page.key),
  ['page:1', 'page:3', 'page:4', 'page:5', 'page:6', 'page:7'],
  'capacity eviction preserves the active page and dirty pages while removing the least-recent clean page',
);
assert.equal(
  trimRetainedActivityPages(capacityPages.map((page) => ({ ...page, dirty: true })), 'page:7', 6).length,
  7,
  'capacity remains soft when every inactive page contains unsaved work',
);

console.log('[activity_page_capacity_test] PASS cases=2');

assert.equal(resolveBusinessActivityTitle({
  authorityName: '项目立项',
  actionTitle: '新项目立项',
  modelLabel: '项目',
}), '项目立项', 'route authority owns the stable activity name');
assert.equal(resolveBusinessActivityTitle({
  actionTitle: '新项目立项',
  modelLabel: '项目',
}), '新项目立项', 'fallback activity names are not decorated with a page mode');

console.log('[activity_page_title_test] PASS cases=2');

assert.equal(
  shouldDeferActivityPageTitle({ routeName: 'model-form', recordId: 'new' }),
  true,
  'new contract forms wait for the published page identity before showing a tab',
);
assert.equal(
  shouldDeferActivityPageTitle({ routeName: 'record', recordId: '157' }),
  false,
  'saved records retain their immediately available record identity',
);
assert.equal(
  shouldDeferActivityPageTitle({ routeName: 'action', recordId: 'new' }),
  false,
  'action carriers keep their existing governed settling lifecycle',
);

console.log('[activity_page_title_publication_test] PASS cases=3');

const persistedRecordInput = {
  routeName: 'record',
  params: { model: 'payment.request', id: '157' },
  query: { action_id: '807', menu_id: '558' },
  selectedRecordId: 9,
};
const persistedRecordKey = resolveActivityRouteKey(persistedRecordInput);
assert.equal(
  persistedRecordKey,
  'record:payment.request:157:action:807:menu:558',
  'persisted record identity includes its action/menu owner',
);
assert.equal(
  resolveActivityRouteKey({ ...persistedRecordInput, selectedRecordId: null }),
  persistedRecordKey,
  'a live record-context seat cannot remount the same persisted record page',
);
const createKey = resolveActivityRouteKey({
  routeName: 'model-form',
  params: { model: 'project.project', id: 'new' },
  query: { action_id: '722', menu_id: '378', view_id: '91', activity_page_id: 'ap_1' },
  selectedRecordId: 9,
});
assert.equal(
  createKey,
  'new:project.project:action:722:menu:378:view:91:record-context:9:ap_1',
  'create forms keep their action/menu/view and activity occurrence',
);
assert.equal(
  resolveActivityRouteKey({ routeName: 'scene-my-work', params: {}, query: {} }),
  'workspace:my-work',
  'my-work is one workspace identity rather than an arbitrary scene cache key',
);
assert.equal(
  resolveActivityRouteKey({ routeName: 'scene', params: { sceneKey: 'projects.ledger' }, query: {} }),
  'scene:projects.ledger:all',
  'the scene path parameter owns the activity identity',
);
assert.equal(
  resolveActivityRouteKey({ routeName: 'scene', params: {}, query: { scene_key: 'projects.ledger' } }),
  '',
  'a duplicate query scene identity cannot create an activity',
);
const roleActivity = (scope: string, title: string, sceneKey = 'entry.roles') => ({
  routeName: 'page', params: { sceneKey },
  query: { activity_scope: scope, activity_title: title },
});
// Full-length identities emitted for a broad company selection.
const companySet = 'a'.repeat(64);
const otherCompanySet = 'b'.repeat(64);
const firstRoleTab = roleActivity(`enterprise-role-assignment:1000000000:1000000015:${companySet}`, '企业角色分配 · 张三');
const secondRoleTab = roleActivity(`enterprise-role-assignment:1000000000:1000000016:${companySet}`, '企业角色分配 · 李四');
assert.equal(resolveActivityRouteKey(firstRoleTab),
  resolveActivityRouteKey(roleActivity(firstRoleTab.query.activity_scope, '企业角色分配 · 张三', 'entry.other-navigation')));
assert.notEqual(resolveActivityRouteKey(firstRoleTab), resolveActivityRouteKey(secondRoleTab));
assert.notEqual(resolveActivityRouteKey(firstRoleTab),
  resolveActivityRouteKey(roleActivity(`enterprise-role-assignment:1000000001:1000000015:${companySet}`, '企业角色分配 · 张三')));
assert.notEqual(resolveActivityRouteKey(firstRoleTab),
  resolveActivityRouteKey(roleActivity(`enterprise-role-assignment:1000000000:1000000015:${otherCompanySet}`, '企业角色分配 · 张三')));

const savedRoleTabs = [firstRoleTab, secondRoleTab].map((tab, index) => {
  const userId = 1000000015 + index;
  const query = new URLSearchParams({
    ...tab.query,
    domain_raw: JSON.stringify([['user_id', '=', userId]]),
    context_raw: JSON.stringify({ default_user_id: userId }),
  });
  return createPage({ key: resolveActivityRouteKey(tab), kind: 'menu_action', route: `/p/entry.roles?${query}` });
});
const restoredRoleTabs = reconcileRestoredActivityPages(
  savedRoleTabs.map((tab) => normalizeRetainedActivityPageIdentity(tab)!),
);
assert.equal(new Set(restoredRoleTabs.map((tab) => tab.key)).size, 2);
restoredRoleTabs.forEach((tab, index) => {
  const { searchParams } = new URL(tab.route!, 'http://activity.local');
  const query = Object.fromEntries(searchParams);
  assert.equal(resolveActivityRouteKey({ ...firstRoleTab, query }), tab.key);
  assert.deepEqual(JSON.parse(query.domain_raw), [['user_id', '=', 1000000015 + index]]);
  assert.deepEqual(JSON.parse(query.context_raw), { default_user_id: 1000000015 + index });
});
assert.equal(scopedActivityTitle(firstRoleTab.query), '企业角色分配 · 张三');
assert.equal(scopedActivityTitle({ activity_title: '无范围标题' }), '');
const pageRecordInput = {
  routeName: 'page',
  params: { sceneKey: 'entry.smart_construction_core.menu_sc_user_payment_apply' },
  query: { record_id: '39' },
  selectedRecordId: 39,
};
const pageRecordKey = resolveActivityRouteKey(pageRecordInput);
assert.equal(
  pageRecordKey,
  'scene:entry.smart_construction_core.menu_sc_user_payment_apply:record:39',
  'a Contract V2 record page identity is owned by its Scene and record id',
);
assert.equal(
  resolveActivityRouteKey({ ...pageRecordInput, selectedRecordId: null }),
  pageRecordKey,
  'a record-context seat change cannot remount the same Contract V2 record page',
);
assert.equal(
  resolveActivityRouteKey({
    routeName: 'page',
    params: { sceneKey: 'projects.list' },
    query: {},
    selectedRecordId: 39,
  }),
  'scene:projects.list:all:record-context:39',
  'record-free Scene pages still bind their live record context',
);
const collection = { ...pageRecordInput, query: {} };
const draft = { ...collection, query: { render_profile: 'create', activity_page_id: 'ap_first' } };
const firstDraftKey = resolveActivityRouteKey(draft);
assert.ok(firstDraftKey);
assert.notEqual(firstDraftKey, resolveActivityRouteKey(collection));
assert.notEqual(firstDraftKey, pageRecordKey);
assert.notEqual(firstDraftKey, resolveActivityRouteKey({ ...draft, query: { ...draft.query, activity_page_id: 'ap_second' } }));
assert.equal(resolveActivityRouteKey({ ...draft, query: { ...draft.query, record_id: 'new' } }), firstDraftKey);
assert.equal(resolveActivityRouteKey({ ...draft, query: { render_profile: 'create' } }), '');
const epochs = { [persistedRecordKey]: 0 };
const advanced = advanceActivityPageCacheEpoch(epochs, persistedRecordKey);
assert.equal(advanced[persistedRecordKey], 1, 'close advances the exact key App reads');
assert.equal(epochs[persistedRecordKey], 0, 'epoch advancement does not mutate prior state');
console.log('[activity_page_cache_identity_test] PASS cases=14');

const actionOwner = { active: true, routeName: 'page', instanceRouteKey: 'action:809:menu:559', currentRouteKey: 'action:809:menu:559' };
assert.equal(isActionPageIdentityOwner(actionOwner), true, 'active action can publish its own title');
assert.equal(isActionPageIdentityOwner({ ...actionOwner, active: false }), false, 'cached action cannot publish');
assert.equal(isActionPageIdentityOwner({ ...actionOwner, currentRouteKey: 'action:609:menu:660' }), false, 'another action instance cannot publish');
assert.equal(isActionPageIdentityOwner({ ...actionOwner, instanceRouteKey: '', currentRouteKey: '' }), false, 'unresolved ownership fails closed');
for (const routeName of ['my-work', 'scene-my-work', 'home', 'scene-home', 'model-form']) {
  const coordinator = createPageIdentityCoordinator();
  const title = routeName.includes('work') ? '我的工作' : '目标页面';
  let identity = coordinator.begin(`/${routeName}`, { fallbackTitle: title });
  // The old action is still active before its deactivation hook runs, and the
  // shared router already points at the destination. It must not publish there.
  if (isActionPageIdentityOwner({ ...actionOwner, routeName })) {
    identity = coordinator.publish(`/${routeName}`, { actionName: '付款申请' })!;
  }
  assert.equal(identity.title, title, `${routeName} keeps its route-owned title during deactivation`);
}
console.log('[action_page_identity_owner_test] PASS cases=9');
