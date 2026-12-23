import assert from 'node:assert/strict';
import { Buffer } from 'node:buffer';
import { setImmediate } from 'node:timers';
import { readFileSync } from 'node:fs';
import { createRequire } from 'node:module';
import test from 'node:test';
import { build } from 'esbuild';

const require = createRequire(import.meta.url);
const api = {
  chatter: ['fetchChatterTimeline', 'fetchCollaborationFollowers', 'searchCollaborationUsers',
    'pollCollaborationEvents', 'postChatterMessage', 'scheduleChatterActivity',
    'updateChatterActivity', 'deleteChatterMessage', 'updateCollaborationFollower'],
  files: ['fileToBase64', 'uploadFile'],
};
const output = await build({
  stdin: {
    contents: `export { createRenderer, ref } from 'vue';
      export { useNativeChatterRuntime } from './src/pages/contractForm/useNativeChatterRuntime';
      export { beginContextTransition } from './src/app/contextEpoch';`,
    resolveDir: 'frontend/apps/web',
  },
  bundle: true, write: false, platform: 'node', format: 'esm', define: { 'import.meta.env': '{}' },
  alias: { vue: require.resolve('vue/dist/vue.runtime.esm-bundler.js') },
  plugins: [{
    name: 'chatter-gateway-fixture',
    setup(builder) {
      builder.onResolve({ filter: /^\.\.\/\.\.\/api\/(chatter|files)$/ }, ({ path }) => ({
        path: path.split('/').at(-1), namespace: 'chatter-fixture',
      }));
      builder.onLoad({ filter: /.*/, namespace: 'chatter-fixture' }, ({ path }) => ({
        contents: api[path].map((name) => `export function ${name}(input) {
          return globalThis.__chatterGateway.${name}(input);
        }`).join('\n'),
      }));
    },
  }],
});
const { createRenderer, ref, useNativeChatterRuntime, beginContextTransition } = await import(
  'data:text/javascript;base64,' + Buffer.from(output.outputFiles[0].text).toString('base64')
);
const renderer = createRenderer({ createComment: () => ({}), insert() {}, remove() {} });
const action = (mode) => ({
  key: mode, label: mode, mode, enabled: true,
  payload: { execute_intent: mode === 'activity' ? 'chatter.activity.schedule' : 'chatter.post' },
});
const file = (name) => ({ name, size: 4, type: 'text/plain' });
const timelineResponse = (scope, items = []) => ({ scope, counts_scope: 'scope', items, counts: { total: items.length } });
const followerResponse = (following = false) => ({
  items: [{ id: 4 }], is_following: following, can_follow: !following, can_unfollow: following,
});

function fixture(t, { events = null, dismissConfirmation, attachmentPaging } = {}) {
  const calls = [];
  const handlers = {
    fetchChatterTimeline: ({ scope }) => timelineResponse(scope),
    fetchCollaborationFollowers: () => followerResponse(),
    searchCollaborationUsers: () => ({ items: [] }),
    fileToBase64: () => ({ data: 'ZmlsZQ==', mimetype: 'text/plain' }),
    uploadFile: () => ({ id: 30 }),
  };
  globalThis.__chatterGateway = Object.fromEntries(Object.values(api).flat().map((name) => [
    name, async (input) => {
      calls.push([name, input]);
      return handlers[name]?.(input);
    },
  ]));
  const recordId = ref(7);
  const surface = ref('initial');
  const active = ref(true);
  const attachmentUploadAllowed = ref(true);
  const currentAction = ref(action('message'));
  let chatter;
  const app = renderer.createApp({
    setup() {
      chatter = useNativeChatterRuntime({
        model: () => 'x.document',
        recordId: () => recordId.value,
        active: () => active.value,
        surfaceIdentity: () => surface.value,
        uploadAttachment: (input, owns) => owns() ? globalThis.__chatterGateway.uploadFile(input) : Promise.resolve(null),
        dismissConfirmation,
        activeChatterAction: () => currentAction.value,
        followerContract: () => ({
          listIntent: 'chatter.followers.list', updateIntent: 'chatter.followers.update',
          actions: { follow: { enabled: true }, unfollow: { enabled: true } },
        }),
        timelineContract: () => ({
          intent: 'chatter.timeline', scopes: ['activity', 'todo', 'attachments'], defaultScope: 'activity', pageSize: attachmentPaging ? 2 : 12,
        }),
        eventsContract: () => events,
        userSearchIntent: () => 'collaboration.users.search',
        attachmentPagingDeclaration: attachmentPaging?.declaration,
        attachmentReadContext: attachmentPaging?.scope,
        canUploadMessageAttachment: () => attachmentUploadAllowed.value,
        attachmentContract: () => ({
          upload: { enabled: true, intent: 'file.upload', max_bytes: 20, accepted_types: ['text/plain'] },
        }),
      });
      return () => null;
    },
  });
  app.mount({});
  t.after(() => { app.unmount(); delete globalThis.__chatterGateway; });
  return {
    chatter, recordId, surface, active, currentAction, attachmentUploadAllowed, handlers,
    requests: (name) => calls.filter(([kind]) => kind === name).map(([, input]) => input),
  };
}

function draftMessage(chatter, value) {
  chatter.activeMode.value = 'message';
  chatter.activeLabel.value = '发送消息';
  chatter.draft.value = value;
}

test('an old post cannot clear the new record draft, release its lock, or refresh it', async (t) => {
  const { chatter, recordId, handlers, requests } = fixture(t);
  const first = Promise.withResolvers();
  const second = Promise.withResolvers();
  handlers.postChatterMessage = ({ res_id }) => res_id === 7 ? first.promise : second.promise;
  draftMessage(chatter, 'first');
  const oldSend = chatter.send();
  recordId.value = 8;
  draftMessage(chatter, 'second');
  const currentSend = chatter.send();
  first.resolve();
  await oldSend;
  assert.equal(chatter.draft.value, 'second');
  assert.equal(chatter.posting.value, true);
  assert.deepEqual(requests('fetchChatterTimeline'), []);
  second.resolve();
  await currentSend;
  assert.equal(chatter.draft.value, '');
  assert.equal(chatter.posting.value, false);
  assert.deepEqual(requests('fetchChatterTimeline').map(({ res_id }) => res_id), [8]);
});

test('posting a note refreshes the activity count and cached timeline while keeping the todo tab', async (t) => {
  const { chatter, currentAction, handlers, requests } = fixture(t);
  const activity = [{ key: 'first' }];
  handlers.fetchChatterTimeline = ({ scope }) => timelineResponse(scope, scope === 'activity' ? [...activity] : [{ key: 'todo' }]);
  handlers.postChatterMessage = () => { activity.unshift({ key: 'note' }); };
  await chatter.selectTimelineScope('activity');
  await chatter.selectTimelineScope('todo');
  assert.equal(chatter.timelineScopeCounts.value.activity, 1);
  currentAction.value = action('note');
  chatter.activeMode.value = 'note';
  chatter.draft.value = 'reviewed';
  await chatter.send();
  assert.equal(chatter.activeTimelineScope.value, 'todo');
  assert.equal(chatter.timelineScopeCounts.value.activity, 2);
  assert.deepEqual(chatter.timeline.value, [{ key: 'todo' }]);

  await chatter.selectTimelineScope('activity');
  assert.deepEqual(chatter.timeline.value, [{ key: 'note' }, { key: 'first' }]);
  assert.deepEqual(requests('fetchChatterTimeline').map(({ scope }) => scope), ['activity', 'todo', 'activity']);
});

test('context transition during encoding prevents attachment upload and message post', async (t) => {
  const { chatter, handlers, requests } = fixture(t);
  const encoding = Promise.withResolvers();
  handlers.fileToBase64 = () => encoding.promise;
  draftMessage(chatter, 'first');
  chatter.selectMessageAttachment(file('first.txt'));
  const sending = chatter.send();
  beginContextTransition();
  draftMessage(chatter, 'new context');
  encoding.resolve({ data: 'ZmlsZQ==', mimetype: 'text/plain' });
  await sending;
  assert.deepEqual(requests('uploadFile'), []);
  assert.deepEqual(requests('postChatterMessage'), []);
  assert.equal(chatter.draft.value, 'new context');
});

test('revoked post authority during encoding blocks both writes and retains the draft', async (t) => {
  const { chatter, currentAction, handlers, requests } = fixture(t);
  const encoding = Promise.withResolvers();
  handlers.fileToBase64 = () => encoding.promise;
  draftMessage(chatter, 'retained');
  chatter.selectMessageAttachment(file('first.txt'));
  const sending = chatter.send();
  currentAction.value.enabled = false;
  encoding.resolve({ data: 'ZmlsZQ==', mimetype: 'text/plain' });
  await sending;
  assert.deepEqual(requests('uploadFile'), []);
  assert.deepEqual(requests('postChatterMessage'), []);
  assert.equal(chatter.draft.value, 'retained');
  assert.match(chatter.error.value, /不可执行/);
});

test('after partial upload failure an explicit retry reuses the staged attachment', async (t) => {
  const { chatter, handlers, requests } = fixture(t);
  handlers.uploadFile = ({ name }) => {
    if (name === 'second.txt') throw new Error('second upload failed');
    return { id: 30 };
  };
  draftMessage(chatter, 'with attachments');
  chatter.selectMessageAttachment(file('first.txt'));
  chatter.selectMessageAttachment(file('second.txt'));
  await chatter.send();
  assert.match(chatter.error.value, /second upload failed/);
  assert.deepEqual(requests('postChatterMessage'), []);

  handlers.uploadFile = () => ({ id: 31 });
  await chatter.send();
  assert.deepEqual(requests('uploadFile').map(({ name }) => name), ['first.txt', 'second.txt', 'second.txt']);
  assert.deepEqual(requests('postChatterMessage')[0].attachment_ids, [30, 31]);
});

test('a current activity receipt keeps edits made while awaiting the write', async (t) => {
  const { chatter, currentAction, handlers, requests } = fixture(t);
  const scheduling = Promise.withResolvers();
  handlers.scheduleChatterActivity = () => scheduling.promise;
  currentAction.value = action('activity');
  await chatter.openAction(currentAction.value);
  chatter.activitySummary.value = 'original summary';
  const pending = chatter.send();
  chatter.activitySummary.value = 'new summary';
  scheduling.resolve();
  await pending;
  assert.equal(requests('scheduleChatterActivity')[0].summary, 'original summary');
  assert.equal(chatter.activitySummary.value, 'new summary');
  assert.equal(chatter.posting.value, false);
  assert.equal(requests('fetchChatterTimeline').length, 2);
});

test('a stale follower read cannot publish failure or release the new read lock', async (t) => {
  const { chatter, surface, handlers } = fixture(t);
  const first = Promise.withResolvers();
  const second = Promise.withResolvers();
  handlers.fetchCollaborationFollowers = () => first.promise;
  const oldRead = chatter.loadFollowers();
  surface.value = 'same record, different menu';
  handlers.fetchCollaborationFollowers = () => second.promise;
  const newRead = chatter.loadFollowers();
  first.reject(new Error('old follower failure'));
  await oldRead;
  assert.equal(chatter.followersLoading.value, true);
  assert.equal(chatter.followerError.value, '');
  second.resolve(followerResponse(true));
  await newRead;
  assert.equal(chatter.followersLoading.value, false);
  assert.equal(chatter.isFollowing.value, true);
});

test('a stale timeline read cannot release a new same-scope read or overwrite its results', async (t) => {
  const { chatter, active, handlers } = fixture(t);
  const first = Promise.withResolvers();
  const second = Promise.withResolvers();
  handlers.fetchChatterTimeline = () => first.promise;
  const oldRead = chatter.loadTimeline();
  active.value = false;
  active.value = true;
  handlers.fetchChatterTimeline = () => second.promise;
  const newRead = chatter.loadTimeline();
  first.resolve(timelineResponse('activity', [{ key: 'old' }]));
  await oldRead;
  assert.equal(chatter.loading.value, true);
  assert.deepEqual(chatter.timeline.value, []);
  second.resolve(timelineResponse('activity', [{ key: 'current' }]));
  await newRead;
  assert.equal(chatter.loading.value, false);
  assert.deepEqual(chatter.timeline.value, [{ key: 'current' }]);
});

test('removed reply or changed mentions during staging cannot dispatch the previous payload', async (t) => {
  const { chatter, handlers, requests } = fixture(t);
  const uploading = Promise.withResolvers();
  const started = Promise.withResolvers();
  handlers.uploadFile = () => { started.resolve(); return uploading.promise; };
  await chatter.openReply({
    id: 19, type: 'message', message: { id: 19, can_reply: true, reply_intent: 'chatter.post' },
  });
  chatter.draft.value = 'reply';
  chatter.selectMessageAttachment(file('reply.txt'));
  const sending = chatter.send();
  await started.promise;
  chatter.selectMentionUser({ id: 10 });
  uploading.resolve({ id: 30 });
  await sending;
  assert.deepEqual(requests('postChatterMessage'), []);
  assert.equal(chatter.draft.value, 'reply');
  await chatter.send();
  assert.deepEqual(requests('postChatterMessage').map(({ parent_id, mention_user_ids, attachment_ids }) =>
    [parent_id, mention_user_ids, attachment_ids]), [[19, [10], [30]]]);
  assert.equal(requests('uploadFile').length, 1);
});

test('a follower write completing on a former record cannot start a follow-up read', async (t) => {
  const { chatter, recordId, handlers, requests } = fixture(t);
  await chatter.loadFollowers();
  const following = Promise.withResolvers();
  handlers.updateCollaborationFollower = () => following.promise;
  const write = chatter.updateFollower('follow');
  recordId.value = 8;
  following.resolve();
  await write;
  assert.deepEqual(requests('fetchCollaborationFollowers').map(({ res_id }) => res_id), [7]);
  assert.equal(chatter.followersLoading.value, false);
});

test('opening the normal message action clears the reply target', async (t) => {
  const { chatter, currentAction, requests } = fixture(t);
  await chatter.openReply({
    id: 19, type: 'message', message: { id: 19, can_reply: true, reply_intent: 'chatter.post' },
  });
  await chatter.openAction(currentAction.value);
  chatter.draft.value = 'standalone';
  await chatter.send();
  assert.equal(requests('postChatterMessage')[0].parent_id, undefined);
});

test('a dismissed message delete cannot release the same row lock on a new surface', { timeout: 3000 }, async (t) => {
  const { chatter, surface, handlers, requests } = fixture(t);
  const first = Promise.withResolvers();
  const firstStarted = Promise.withResolvers();
  const second = Promise.withResolvers();
  const secondStarted = Promise.withResolvers();
  const entry = { type: 'message', id: 19, message: { id: 19, can_delete: true, delete_intent: 'chatter.message.delete' } };
  handlers.deleteChatterMessage = () => { firstStarted.resolve(); return first.promise; };
  const oldDelete = chatter.deleteMessage(entry, async () => true);
  await firstStarted.promise;
  surface.value = 'other scene';
  handlers.deleteChatterMessage = () => { secondStarted.resolve(); return second.promise; };
  const newDelete = chatter.deleteMessage(entry, async () => true);
  await secondStarted.promise;
  first.reject(new Error('old delete failure'));
  await oldDelete;
  assert.deepEqual(chatter.messageDeletingIds.value, [19]);
  assert.notEqual(chatter.error.value, 'old delete failure');
  assert.deepEqual(requests('fetchChatterTimeline'), []);
  second.resolve();
  await newDelete;
  assert.deepEqual(chatter.messageDeletingIds.value, []);
  assert.equal(requests('fetchChatterTimeline').length, 1);
});

test('an obsolete poll cannot publish its response or block polling on the active surface', { timeout: 3000 }, async (t) => {
  const first = Promise.withResolvers();
  const oldStarted = Promise.withResolvers();
  const second = Promise.withResolvers();
  const newStarted = Promise.withResolvers();
  const { chatter, active, handlers, requests } = fixture(t, { events: {
    enabled: true, intent: 'chatter.events.poll', mode: 'poll', intervalMs: 60_000, initialCursor: 4,
    pauseWhenHidden: true, signalKind: 'timeline_refresh',
  } });
  handlers.pollCollaborationEvents = () => { oldStarted.resolve(); return first.promise; };
  await oldStarted.promise;
  active.value = false;
  active.value = true;
  handlers.pollCollaborationEvents = () => { newStarted.resolve(); return second.promise; };
  await newStarted.promise;
  first.resolve({});
  second.resolve({ mode: 'poll', cursor: 4, has_more: false, signals: [] });
  await new Promise(setImmediate);
  assert.deepEqual(requests('pollCollaborationEvents').map(({ last_event_id }) => last_event_id), [4, 4]);
  assert.equal(chatter.error.value, '');
  assert.deepEqual(requests('fetchChatterTimeline'), []);
});

test('a confirmation is dismissed on surface change and its late approval cannot dispatch', async (t) => {
  const dismissed = [];
  const { chatter, recordId, requests } = fixture(t, {
    dismissConfirmation: (owner) => dismissed.push(owner),
  });
  const approval = Promise.withResolvers();
  let promptOwner;
  const entry = { type: 'message', id: 19, message: { id: 19, can_delete: true, delete_intent: 'chatter.message.delete' } };
  const oldDelete = chatter.deleteMessage(entry, (owner) => {
    promptOwner = owner;
    return approval.promise;
  });
  assert.ok(promptOwner);
  recordId.value = 8;
  assert.deepEqual(dismissed, [promptOwner]);
  approval.resolve(true);
  await oldDelete;
  assert.deepEqual(requests('deleteChatterMessage'), []);
});

test('a directory response cannot publish after superseding its search query', async (t) => {
  const { chatter, handlers } = fixture(t);
  const oldResults = Promise.withResolvers();
  handlers.searchCollaborationUsers = ({ query }) => query === 'first'
    ? oldResults.promise : { items: [{ id: 2, name: 'Second' }] };
  chatter.userQuery.value = 'first';
  const oldSearch = chatter.loadUsers('first');
  chatter.userQuery.value = 'second';
  await chatter.loadUsers('second');
  oldResults.resolve({ items: [{ id: 1, name: 'First' }] });
  await oldSearch;
  assert.deepEqual(chatter.userOptions.value, [{ id: 2, name: 'Second' }]);
});


const attachmentSchema = JSON.parse(readFileSync('docs/architecture/unified_page_contract_v2/unified_page_contract_v2.schema.json', 'utf8'));
const anchorPolicy = Object.fromEntries(Object.entries(attachmentSchema.$defs.attachmentTimelinePagingPolicy.properties)
  .map(([name, field]) => [name, field.const]));
const anchor = 'a'.repeat(64);
const businessScope = { allowed_company_ids: [3], current_project_id: 11 };

function attachments(ids, offset, total) {
  const next = offset + ids.length < total ? offset + ids.length : null;
  return { scope: 'attachments', counts_scope: 'scope', counts: { attachments: total, total },
    items: ids.map(id => ({ type: 'attachment', key: 'attachment:' + id, id, attachment: { id } })),
    paging: { offset, limit: 2, next_offset: next, has_more: next !== null,
      ...(next !== null ? { next_attachment_page_anchor: anchor } : {}) },
  };
}

for (const status of [403, 404, 503]) {
  test(`a background activity refresh returning ${status} applies the correct scope policy`, async (t) => {
    const { chatter, handlers, requests } = fixture(t, {
      attachmentPaging: { declaration: () => anchorPolicy, scope: () => businessScope },
    });
    let posted = false;
    handlers.postChatterMessage = () => { posted = true; };
    handlers.fetchChatterTimeline = ({ scope }) => {
      if (scope === 'activity' && posted) throw Object.assign(new Error('timeline request failed'), { status });
      return scope === 'attachments' ? attachments(posted ? [] : [6], 0, posted ? 0 : 1)
        : timelineResponse(scope, [{ key: 'todo' }]);
    };
    await chatter.selectTimelineScope('attachments');
    await chatter.selectTimelineScope('todo');
    draftMessage(chatter, 'plain message');
    await chatter.send();

    const lostAuthority = status === 403 || status === 404;
    assert.equal(chatter.unavailable.value, lostAuthority);
    assert.equal(chatter.activeTimelineScope.value, lostAuthority ? null : 'todo');
    assert.deepEqual(chatter.timelineScopeCounts.value, lostAuthority ? {} : { todo: 1, attachments: 1 });
    assert.deepEqual(chatter.timeline.value, lostAuthority ? [] : [{ key: 'todo' }]);

    await chatter.selectTimelineScope('attachments');
    const attachmentReads = requests('fetchChatterTimeline').filter(({ scope }) => scope === 'attachments');
    assert.equal(attachmentReads.length, lostAuthority ? 2 : 1);
    assert.deepEqual(chatter.timeline.value.map(({ id }) => id), lostAuthority ? [] : [6]);
  });
}

for (const currentScope of ['attachments', 'todo']) {
  test(`an attached message refreshes activity and refreshes attachments at the correct time from ${currentScope}`, async (t) => {
    const { chatter, handlers, requests } = fixture(t, {
      attachmentPaging: { declaration: () => anchorPolicy, scope: () => businessScope },
    });
    let posted = false;
    handlers.postChatterMessage = () => { posted = true; };
    handlers.fetchChatterTimeline = ({ scope }) => scope === 'attachments'
      ? attachments(posted ? [30, 6] : [6], 0, posted ? 2 : 1)
      : timelineResponse(scope, scope === 'activity' && posted ? [{ key: 'message' }, { key: 'first' }] : [{ key: 'first' }]);
    await chatter.selectTimelineScope('activity');
    await chatter.selectTimelineScope('attachments');
    await chatter.selectTimelineScope(currentScope);
    draftMessage(chatter, 'message with attachment');
    chatter.selectMessageAttachment(file('new.txt'));
    await chatter.send();

    assert.deepEqual(requests('postChatterMessage')[0].attachment_ids, [30]);
    assert.equal(chatter.activeTimelineScope.value, currentScope);
    assert.equal(chatter.timelineScopeCounts.value.activity, 2);
    const attachmentReads = () => requests('fetchChatterTimeline').filter(({ scope }) => scope === 'attachments');
    assert.equal(attachmentReads().length, currentScope === 'attachments' ? 2 : 1);
    assert.equal(chatter.timelineScopeCounts.value.attachments, currentScope === 'attachments' ? 2 : undefined);

    await chatter.selectTimelineScope('attachments');
    assert.equal(attachmentReads().length, 2);
    assert.equal(chatter.timelineScopeCounts.value.attachments, 2);
    assert.deepEqual(chatter.timeline.value.map(({ id }) => id), [30, 6]);
  });
}

test('an attachment continuation carries its original anchor and a changed prefix reloads only once', async (t) => {
  const { chatter, handlers, requests } = fixture(t, {
    attachmentPaging: { declaration: () => anchorPolicy, scope: () => businessScope },
    events: { enabled: true, intent: 'chatter.events.poll', mode: 'poll', intervalMs: 60000, initialCursor: 0,
      pauseWhenHidden: true, signalKind: 'timeline_refresh' },
  });
  let pages = 0;
  handlers.fetchChatterTimeline = ({ offset }) => {
    if (++pages === 1) return attachments([6, 9], 0, 4);
    if (offset) throw Object.assign(new Error('conflict'), { status: 409, reasonCode: 'ATTACHMENT_PAGE_CHANGED' });
    return attachments([7, 6], 0, 4);
  };
  await chatter.selectTimelineScope('attachments');
  await chatter.loadMoreTimeline();
  const wire = requests('fetchChatterTimeline');
  assert.deepEqual(wire.map(request => [request.offset, request.attachment_page_anchor]), [[0, undefined], [2, anchor], [0, undefined]]);
  assert.ok(wire.every(request => request.model === 'x.document' && request.res_id === 7
    && JSON.stringify(request.context) === JSON.stringify(businessScope)));
  assert.deepEqual(chatter.timeline.value.map(item => item.id), [7, 6]);
  assert.equal(chatter.error.value, '');
});

test('a scope change discards the old anchor and suppresses a late conflict restart', async (t) => {
  const scope = ref(businessScope);
  const { chatter, handlers, requests } = fixture(t, {
    attachmentPaging: { declaration: () => anchorPolicy, scope: () => scope.value },
  });
  const late = Promise.withResolvers();
  handlers.fetchChatterTimeline = ({ offset, context }) => offset ? late.promise
    : context.current_project_id === 11 ? attachments([6, 9], 0, 4) : attachments([42], 0, 1);
  await chatter.selectTimelineScope('attachments');
  const old = chatter.loadMoreTimeline();
  scope.value = { ...businessScope, current_project_id: 12 };
  late.reject(Object.assign(new Error('stale conflict'), { status: 409, reasonCode: 'ATTACHMENT_PAGE_CHANGED' }));
  await old;
  assert.deepEqual(requests('fetchChatterTimeline').map(({ offset, context }) => [offset, context.current_project_id]),
    [[0, 11], [2, 11], [0, 12]]);
  assert.deepEqual(chatter.timeline.value.map(item => item.id), [42]);
});

test('anchored attachments never append without a valid continuation and other scopes omit the anchor', async (t) => {
  const { chatter, handlers, requests } = fixture(t, {
    attachmentPaging: { declaration: () => anchorPolicy, scope: () => businessScope },
  });
  handlers.fetchChatterTimeline = ({ scope }) => {
    if (scope !== 'attachments') return timelineResponse(scope);
    const data = attachments([6, 9], 0, 4);
    delete data.paging.next_attachment_page_anchor;
    return data;
  };
  await chatter.selectTimelineScope('attachments');
  assert.match(chatter.error.value, /分页契约/);
  assert.equal(chatter.timelineHasMore.value, false);
  await chatter.loadMoreTimeline();
  await chatter.selectTimelineScope('activity');
  assert.deepEqual(requests('fetchChatterTimeline').map(({ scope, attachment_page_anchor }) => [scope, attachment_page_anchor]),
    [['attachments', undefined], ['activity', undefined]]);
});


test('attachments respect revoked record upload authority before reading or writing', async (t) => {
  const { chatter, attachmentUploadAllowed, requests } = fixture(t);
  draftMessage(chatter, '消息正文');
  const file = new File(['draft'], 'source.txt', { type: 'text/plain' });
  attachmentUploadAllowed.value = false;
  chatter.selectMessageAttachment(file);
  assert.equal(chatter.messageAttachmentFiles.value.length, 0);
  assert.match(chatter.error.value, /未授权上传附件/);
  attachmentUploadAllowed.value = true;
  chatter.selectMessageAttachment(file);
  assert.equal(chatter.messageAttachmentFiles.value.length, 1);
  attachmentUploadAllowed.value = false;
  await chatter.send();
  assert.equal(requests('fileToBase64').length, 0);
  assert.equal(requests('uploadFile').length, 0);
  assert.equal(requests('postChatterMessage').length, 0);
  assert.equal(chatter.messageAttachmentFiles.value.length, 1);
  assert.match(chatter.error.value, /未授权上传附件/);
});
