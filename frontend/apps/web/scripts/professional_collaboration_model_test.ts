import assert from 'node:assert/strict';
import { canDeleteCollaborationAttachment, canDeleteCollaborationMessage, canDownloadAttachment, canDownloadCollaborationAttachment, canExecuteCollaborationCreateAction, canReplyCollaborationMessage, canUpdateCollaborationActivity, collaborationActionAllowsNotificationRecipients, collaborationActionDeclaresField, collaborationCapabilityReadiness, collaborationTimelineScopePresentation, collaborationTimelineScopeViews, formatCollaborationTimelineMeta, isCollaborationAuthorityAbsence, mergeCollaborationUserOptions, parseActivityEntry, parseMessageEntry, visibleCollaborationTimeline } from '../src/pages/contractForm/professionalCollaborationModel';
import {
  nativeAttachmentAcceptedTypes,
  nativeAttachmentMimetypeAllowed,
  nativeAttachmentUploadEnabled,
  nativeChatterActionsFromContract,
  resolveNativeCollaborationEventsContract,
  resolveNativeTimelineContract,
} from '../src/pages/contractForm/collaborationContract';
import {
  collaborationPollCanRun,
  collaborationPollRefreshesTimeline,
  decodeCollaborationPollResponse,
} from '../src/pages/contractForm/collaborationRealtime';

assert.deepEqual(collaborationCapabilityReadiness({ hasCommentAction: true, hasAttachmentAuthority: true, hasActivityAction: true, hasFollowerAuthority: true }), {
  comment: 'ready', attachment: 'ready', activity: 'ready', follower: 'ready',
});
assert.deepEqual(collaborationCapabilityReadiness({ hasCommentAction: false, hasAttachmentAuthority: false, hasActivityAction: false, hasFollowerAuthority: false }), {
  comment: 'fail_closed', attachment: 'fail_closed', activity: 'fail_closed', follower: 'fail_closed',
});
assert.deepEqual(collaborationTimelineScopeViews({
  scopes: ['activity', 'todo', 'attachments', 'audit'],
  auditAuthorized: false,
  counts: { activity: 4, todo: 0, attachments: 2, audit: 9 },
}), [
  { scope: 'activity', label: '动态', emptyLabel: '暂无动态', count: 4 },
  { scope: 'todo', label: '待办', emptyLabel: '暂无待办', count: 0 },
  { scope: 'attachments', label: '附件', emptyLabel: '暂无附件', count: 2 },
], 'only authorized contract scopes render in declaration order');
assert.deepEqual(collaborationTimelineScopeViews({
  scopes: ['audit', 'todo'],
  auditAuthorized: true,
  counts: { audit: -1, todo: 2.5 },
}), [
  { scope: 'audit', label: '操作记录', emptyLabel: '暂无操作记录' },
  { scope: 'todo', label: '待办', emptyLabel: '暂无待办' },
], 'invalid counts are absent instead of inferred');
assert.equal(collaborationTimelineScopePresentation('attachments').emptyLabel, '暂无附件');
const entries = [{ key: 'm', type: 'message' }, { key: 'a', type: 'audit' }, { key: 't', type: 'activity' }] as never;
assert.deepEqual(visibleCollaborationTimeline(entries).map((entry) => entry.key), ['m', 't']);
assert.equal(formatCollaborationTimelineMeta('plain'), 'plain');
assert.match(formatCollaborationTimelineMeta('at 2026-08-25T08:30:00Z'), /2026/);
const beijingTime = '2026/11/30 11:55';
assert.equal(formatCollaborationTimelineMeta('2026-11-30T03:55:50+00:00', 'zh_CN', 'Asia/Shanghai'), beijingTime);
assert.equal(formatCollaborationTimelineMeta('2026-11-30T03:55:50', 'zh_CN', 'Asia/Shanghai'), beijingTime);
assert.equal(formatCollaborationTimelineMeta('2026-11-30T11:55:50+08:00', 'zh_CN', 'Asia/Shanghai'), beijingTime);
assert.equal(formatCollaborationTimelineMeta('2026-11-30T16:05:00Z', 'zh_CN', 'Asia/Shanghai'), '2026/12/01 00:05');
assert.equal(formatCollaborationTimelineMeta('2026-11-30', 'zh_CN', 'America/Los_Angeles'), '2026-11-30');
assert.equal(formatCollaborationTimelineMeta('2026-11-30T03:55:50+00:00', 'en_US', 'UTC'), '11/30/2026, 03:55');
assert.match(
  formatCollaborationTimelineMeta('at 2026-08-25T08:30:00Z', 'en_US'),
  /08\/25\/2026/,
  'collaboration metadata consumes the caller locale',
);
const previousDocument = Object.getOwnPropertyDescriptor(globalThis, 'document');
Object.defineProperty(globalThis, 'document', {
  configurable: true,
  value: { documentElement: { lang: 'de-DE' } },
});
try {
  assert.equal(
    formatCollaborationTimelineMeta('at 2026-08-25T08:30:00Z'),
    formatCollaborationTimelineMeta('at 2026-08-25T08:30:00Z', 'de-DE'),
    'collaboration metadata must use the runtime locale by default',
  );
} finally {
  if (previousDocument) Object.defineProperty(globalThis, 'document', previousDocument);
  else Reflect.deleteProperty(globalThis, 'document');
}
assert.equal(canDownloadCollaborationAttachment({ key: 'missing', type: 'attachment', attachment: { id: 1, name: 'a' } } as never), false);
assert.equal(canDownloadCollaborationAttachment({ key: 'denied', type: 'attachment', attachment: { id: 1, name: 'a', can_download: false } } as never), false);
assert.equal(canDownloadCollaborationAttachment({ key: 'missing-intent', type: 'attachment', attachment: { id: 1, name: 'a', can_download: true } } as never), false);
assert.equal(canDownloadCollaborationAttachment({ key: 'wrong-intent', type: 'attachment', attachment: { id: 1, name: 'a', can_download: true, download_intent: 'file.preview' } } as never), false);
assert.equal(canDownloadCollaborationAttachment({ key: 'allowed', type: 'attachment', attachment: { id: 1, name: 'a', can_download: true, download_intent: 'file.download' } } as never), true);
assert.equal(canDeleteCollaborationAttachment({ key: 'missing-delete', type: 'attachment', attachment: { id: 1, can_delete: true } } as never), false);
assert.equal(canDeleteCollaborationAttachment({ key: 'wrong-intent', type: 'attachment', attachment: { id: 1, can_delete: true, delete_intent: 'file.delete' } } as never), false);
assert.equal(canDeleteCollaborationAttachment({ key: 'delete', type: 'attachment', attachment: { id: 1, can_delete: true, delete_intent: 'chatter.attachment.delete' } } as never), true);
assert.equal(canUpdateCollaborationActivity({ key: 'missing', type: 'activity', activity: { id: 1 } } as never, 'done'), false);
assert.equal(canUpdateCollaborationActivity({ key: 'wrong-intent', type: 'activity', activity: { id: 1, can_complete: true, update_intent: 'mail.activity.update' } } as never, 'done'), false);
assert.equal(canUpdateCollaborationActivity({ key: 'missing-id', type: 'activity', activity: { can_complete: true, update_intent: 'chatter.activity.update' } } as never, 'done'), false);
assert.equal(canUpdateCollaborationActivity({ key: 'denied', type: 'activity', activity: { id: 1, can_cancel: false, update_intent: 'chatter.activity.update' } } as never, 'cancel'), false);
assert.equal(canUpdateCollaborationActivity({ key: 'complete', type: 'activity', activity: { id: 1, can_complete: true, update_intent: 'chatter.activity.update' } } as never, 'done'), true);
assert.equal(canUpdateCollaborationActivity({ key: 'cancel', type: 'activity', activity: { id: 1, can_cancel: true, update_intent: 'chatter.activity.update' } } as never, 'cancel'), true);
assert.equal(canExecuteCollaborationCreateAction(null, 'message'), false);
assert.equal(canExecuteCollaborationCreateAction({ enabled: false, mode: 'message' } as never, 'message'), false);
assert.equal(canExecuteCollaborationCreateAction({ enabled: true, mode: 'note' } as never, 'message'), false);
assert.equal(canExecuteCollaborationCreateAction({ enabled: true, mode: 'message', payload: {} } as never, 'message'), false);
assert.equal(canExecuteCollaborationCreateAction({ enabled: true, mode: 'message', payload: { execute_intent: 'mail.message.create' } } as never, 'message'), false);
assert.equal(canExecuteCollaborationCreateAction({ enabled: true, mode: 'message', payload: { execute_intent: 'chatter.post' } } as never, 'message'), true);
assert.equal(canExecuteCollaborationCreateAction({ enabled: true, mode: 'note', payload: { execute_intent: 'chatter.post' } } as never, 'note'), true);
assert.equal(canExecuteCollaborationCreateAction({ enabled: true, mode: 'activity', payload: { execute_intent: 'chatter.post' } } as never, 'activity'), false);
assert.equal(canExecuteCollaborationCreateAction({ enabled: true, mode: 'activity', payload: { execute_intent: 'chatter.activity.schedule' } } as never, 'activity'), true);
assert.equal(nativeChatterActionsFromContract({ enabled: true, actions: [{ key: 'message', intent: 'message', payload: { mode: 'message' } }] }, { model: 'x.model', recordId: 1 })[0]?.enabled, false);
assert.equal(nativeChatterActionsFromContract({ enabled: true, actions: [{ key: 'message', intent: 'message', payload: { mode: 'message', execute_intent: 'chatter.post' } }] }, { model: 'x.model', recordId: 1 })[0]?.enabled, true);
assert.equal(nativeChatterActionsFromContract({ enabled: true, actions: [{ key: 'activity', intent: 'activity', payload: { mode: 'activity', execute_intent: 'chatter.post' } }] }, { model: 'x.model', recordId: 1 })[0]?.enabled, false);
assert.equal(nativeChatterActionsFromContract({ enabled: true, actions: [{ key: 'activity', intent: 'activity', payload: { mode: 'activity', execute_intent: 'chatter.activity.schedule' } }] }, { model: 'x.model', recordId: 1 })[0]?.enabled, true);
assert.equal(collaborationActionAllowsNotificationRecipients({ mode: 'message', payload: {} } as never), false);
assert.equal(collaborationActionAllowsNotificationRecipients({ mode: 'message', payload: { allows_notification_recipients: true } } as never), true);
assert.equal(collaborationActionAllowsNotificationRecipients({ mode: 'note', payload: { allows_notification_recipients: true } } as never), false);
assert.equal(collaborationActionAllowsNotificationRecipients({ mode: 'activity', payload: { allows_notification_recipients: true } } as never), false);
assert.equal(collaborationActionDeclaresField({ payload: {} } as never, 'user_id'), false);
assert.equal(collaborationActionDeclaresField({ payload: { fields: [] } } as never, 'user_id'), false);
assert.equal(collaborationActionDeclaresField({ payload: { fields: [{ name: 'summary' }] } } as never, 'user_id'), false);
assert.equal(collaborationActionDeclaresField({ payload: { fields: [{ name: 'user_id' }] } } as never, 'user_id'), true);
assert.deepEqual(
  mergeCollaborationUserOptions(
    [
      { id: 2, name: 'Administrator' },
      { id: 16, name: '李慧敏' },
    ],
    [{ id: 16, name: '李慧敏' }],
    [],
  ),
  [{ id: 16, name: '李慧敏' }],
  'a non-empty search result replaces stale unselected candidates',
);
assert.deepEqual(
  mergeCollaborationUserOptions(
    [{ id: 16, name: '李慧敏' }],
    [{ id: 17, name: '刘晓东' }],
    [16],
  ),
  [{ id: 16, name: '李慧敏' }, { id: 17, name: '刘晓东' }],
  'a selected recipient remains available while the query changes',
);
assert.equal(nativeAttachmentUploadEnabled({ enabled: true }), false);
assert.equal(nativeAttachmentUploadEnabled({ enabled: true, upload: { enabled: false } }), false);
assert.equal(nativeAttachmentUploadEnabled({ enabled: true, upload: { enabled: true } }), false);
assert.equal(nativeAttachmentUploadEnabled({ enabled: true, upload: { enabled: true, intent: 'ir.attachment.create' } }), false);
assert.equal(nativeAttachmentUploadEnabled({ enabled: true, upload: { enabled: true, intent: 'file.upload' } }), false);
assert.equal(nativeAttachmentUploadEnabled({ enabled: true, upload: { enabled: true, intent: 'file.upload', max_bytes: 1024 } }), false);
assert.equal(nativeAttachmentUploadEnabled({ enabled: true, upload: { enabled: true, intent: 'file.upload', max_bytes: 1024, accepted_types: ['text/plain'] } }), true);
assert.deepEqual(nativeAttachmentAcceptedTypes({ upload: { accepted_types: [' TEXT/PLAIN ', 'image/*', 'text/plain'] } }), ['text/plain', 'image/*']);
assert.equal(nativeAttachmentAcceptedTypes({ upload: { accepted_types: ['text/plain', 7] } }), null);
assert.equal(nativeAttachmentMimetypeAllowed('text/plain; charset=utf-8', ['text/plain']), true);
assert.equal(nativeAttachmentMimetypeAllowed('image/png', ['image/*']), true);
assert.equal(nativeAttachmentMimetypeAllowed('application/pdf', ['image/*']), false);
assert.equal(canDownloadAttachment({ id: 1, can_download: true, download_intent: 'file.download' }), true);
assert.equal(canDownloadAttachment({ id: 1, can_download: true, download_intent: 'file.preview' }), false);
assert.equal(canDownloadAttachment({ id: 1, can_download: false, download_intent: 'file.download' }), false);
assert.deepEqual(resolveNativeTimelineContract({
  timeline: {
    enabled: true,
    intent: 'chatter.timeline',
    include_audit: false,
    page_size: 40,
    scopes: ['activity', 'todo', 'attachments', 'audit'],
    default_scope: 'activity',
  },
}), {
  enabled: true,
  intent: 'chatter.timeline',
  includeAudit: false,
  pageSize: 40,
  scopes: ['activity', 'todo', 'attachments', 'audit'],
  defaultScope: 'activity',
});
assert.equal(resolveNativeTimelineContract({}), null, 'a missing timeline declaration fails closed');
assert.equal(resolveNativeTimelineContract({ timeline: {
  enabled: false, intent: 'chatter.timeline', include_audit: true, page_size: 40,
  scopes: ['activity'], default_scope: 'activity',
} }), null, 'a disabled timeline declaration does not execute a request');
assert.equal(resolveNativeTimelineContract({ timeline: {
  enabled: true, intent: 'chatter.feed', include_audit: true, page_size: 40,
  scopes: ['activity'], default_scope: 'activity',
} }), null, 'the declared timeline intent is exact');
assert.equal(resolveNativeTimelineContract({ timeline: {
  enabled: true, intent: 'chatter.timeline', include_audit: true, page_size: 0,
  scopes: ['activity'], default_scope: 'activity',
} }), null, 'the declared page size must be a positive integer');
assert.equal(resolveNativeTimelineContract({ timeline: {
  enabled: true, intent: 'chatter.timeline', include_audit: 'true', page_size: 40,
  scopes: ['activity'], default_scope: 'activity',
} }), null, 'the declared audit preference must be a boolean');
const eventContract = resolveNativeCollaborationEventsContract({
  events: {
    enabled: true,
    mode: 'poll',
    intent: 'chatter.events.poll',
    interval_ms: 15000,
    initial_cursor: 0,
    pause_when_hidden: true,
    signal_kind: 'timeline_refresh',
  },
});
assert.deepEqual(eventContract, {
  enabled: true,
  mode: 'poll',
  intent: 'chatter.events.poll',
  intervalMs: 15000,
  initialCursor: 0,
  pauseWhenHidden: true,
  signalKind: 'timeline_refresh',
});
assert.equal(resolveNativeCollaborationEventsContract({}), null, 'missing event polling declaration fails closed');
assert.equal(resolveNativeCollaborationEventsContract({ events: {
  enabled: true, mode: 'timeout', intent: 'chatter.events.poll', interval_ms: 15000,
  initial_cursor: 0, pause_when_hidden: true, signal_kind: 'timeline_refresh',
} }), null, 'poll mode is exact');
assert.equal(resolveNativeCollaborationEventsContract({ events: {
  enabled: true, mode: 'poll', intent: 'chatter.events.poll', interval_ms: 999,
  initial_cursor: 0, pause_when_hidden: true, signal_kind: 'timeline_refresh',
} }), null, 'the interval is contract-owned and bounded');
const eventResponse = decodeCollaborationPollResponse({
  mode: 'poll',
  cursor: 12,
  has_more: false,
  signals: [{ kind: 'timeline_refresh', event_id: 12, model: 'project.task', res_id: 7 }],
}, eventContract!, 5);
assert.equal(collaborationPollRefreshesTimeline({
  response: eventResponse,
  contract: eventContract!,
  model: 'project.task',
  recordId: 7,
}), true);
assert.equal(collaborationPollRefreshesTimeline({
  response: eventResponse,
  contract: eventContract!,
  model: 'project.task',
  recordId: 8,
}), false, 'another record never refreshes the active timeline');
assert.equal(collaborationPollCanRun({ contract: eventContract, active: true, hidden: false }), true);
assert.equal(collaborationPollCanRun({ contract: eventContract, active: true, hidden: true }), false);
assert.equal(collaborationPollCanRun({ contract: eventContract, active: false, hidden: false }), false);
assert.equal(collaborationPollCanRun({
  contract: { ...eventContract!, pauseWhenHidden: false },
  active: true,
  hidden: true,
}), true, 'the frontend honors a contract that explicitly allows hidden polling');
assert.throws(() => decodeCollaborationPollResponse({
  mode: 'poll', cursor: 4, has_more: false, signals: [],
}, eventContract!, 5), /契约/, 'cursor rollback fails closed');
assert.throws(() => decodeCollaborationPollResponse({
  mode: 'poll',
  cursor: 12,
  has_more: false,
  signals: [{ kind: 'timeline_refresh', event_id: 12, model: '', res_id: 7 }],
}, eventContract!, 5), /契约/, 'unscoped event signals fail closed');
assert.equal(canReplyCollaborationMessage({ key: 'missing-reply', type: 'message', message: { id: 1 } } as never), false);
assert.equal(canReplyCollaborationMessage({ key: 'missing-intent', type: 'message', message: { id: 1, can_reply: true } } as never), false);
assert.equal(canReplyCollaborationMessage({ key: 'wrong-intent', type: 'message', message: { id: 1, can_reply: true, reply_intent: 'mail.message.reply' } } as never), false);
assert.equal(canReplyCollaborationMessage({ key: 'missing-id', type: 'message', message: { can_reply: true, reply_intent: 'chatter.post' } } as never), false);
assert.equal(canReplyCollaborationMessage({ key: 'reply', type: 'message', message: { id: 1, can_reply: true, reply_intent: 'chatter.post' } } as never), true);
assert.equal(canDeleteCollaborationMessage({ key: 'missing-delete', type: 'message', message: { id: 1, can_delete: true } } as never), false);
assert.equal(canDeleteCollaborationMessage({ key: 'wrong-delete', type: 'message', message: { id: 1, can_delete: true, delete_intent: 'mail.message.unlink' } } as never), false);
assert.equal(canDeleteCollaborationMessage({ key: 'delete', type: 'message', message: { id: 1, can_delete: true, delete_intent: 'chatter.message.delete' } } as never), true);
assert.deepEqual(parseActivityEntry({ key: 'missing-status', type: 'activity', title: '计划', activity: { id: 1, deadline: '2020-01-01' } } as never).status, 'unknown');
const legacyDueDate = parseActivityEntry({
  key: 'legacy-due-date', type: 'activity', at: '2026-11-30T00:00:00', at_kind: 'due',
  activity: { deadline: '2026-11-30T00:00:00', status: 'pending' },
} as never, 'zh_CN', 'America/Los_Angeles');
assert.equal(legacyDueDate.deadlineLabel, '2026-11-30');
assert.equal(legacyDueDate.atLabel, '2026-11-30');
assert.deepEqual(parseActivityEntry({ key: 'overdue', type: 'activity', title: '计划', activity: { id: 1, status: 'overdue', status_label: '已逾期' } } as never).statusLabel, '已逾期');
// The timeline authority gates a rebuildable projection by the current business
// scope, so a readable record outside that scope answers NOT_FOUND. That is a
// declared neutral state, not a record-level failure; a system/network failure
// must still surface as an error.
assert.equal(isCollaborationAuthorityAbsence({ status: 404, reasonCode: 'NOT_FOUND' }), true, 'in-scope-miss on a rebuildable projection is an authority absence');
assert.equal(isCollaborationAuthorityAbsence({ status: 403 }), true, 'an authority permission boundary is an authority absence');
assert.equal(isCollaborationAuthorityAbsence({ reasonCode: 'PERMISSION_DENIED' }), true, 'a permission reason code is an authority absence without a numeric status');
assert.equal(isCollaborationAuthorityAbsence({ status: 500, reasonCode: 'SYSTEM_ERROR' }), false, 'a system failure must stay a visible error');
assert.equal(isCollaborationAuthorityAbsence({ status: 0, reasonCode: 'NETWORK_ERROR' }), false, 'a network failure must stay a visible error');
assert.equal(isCollaborationAuthorityAbsence(new Error('boom')), false, 'an untyped error must stay a visible error');
assert.equal(isCollaborationAuthorityAbsence(null), false, 'a missing cause is not an authority absence');
// FEPC-09 observed author/body pairs; remaining envelope fields are synthetic.
const observedMessages = [
  ['OdooBot', ''],
  ['项目审批岗', '项目立项已通过，尚未启动。'],
  ['项目审批岗', '项目初始化已完成：已建立项目管理对象；任务根节点已就绪；成本/资金/风险承载采用按业务事件驱动补充。'],
  ['项目审批岗', '项目 创建'],
];
const punctuationBodies = ['进度: 已完成', '说明：保留前缀', '阶段·正文', '甲 · 乙: 丙：丁', '  开头：内容\n下一行  ', '<b>说明：</b>原文'];
const messageCases = [
  ...observedMessages.map(([author, body]) => ({ author, body })),
  ...punctuationBodies.map((body) => ({ author: '服务端作者', body })),
];
let messageAssertions = 0;
for (const [index, sample] of messageCases.entries()) {
  const entry = { key: `message-${index}`, type: 'message', typeLabel: '备注', title: '标题不能替代正文',
    meta: '元信息不能替代作者', body: sample.body, at: '2026-10-28T03:40:21',
    message: { id: index + 1, author_name: sample.author, can_reply: true, reply_intent: 'chatter.post' } };
  const before = JSON.stringify(entry);
  const parsed = parseMessageEntry(entry);
  assert.equal(parsed.author, sample.author); messageAssertions++;
  assert.equal(parsed.body, sample.body); messageAssertions++;
  assert.equal(parsed.at, entry.at); messageAssertions++;
  assert.equal(parsed.atLabel, formatCollaborationTimelineMeta(entry.at)); messageAssertions++;
  assert.equal(parsed.icon, 'chat'); messageAssertions++;
  assert.equal(canReplyCollaborationMessage(entry), true); messageAssertions++;
  assert.equal(JSON.stringify(entry), before); messageAssertions++;
}
for (const message of [undefined, {}, { author_name: '' }]) {
  const parsed = parseMessageEntry({ key: 'missing-author', type: 'message', typeLabel: '备注', title: '标题',
    meta: '元信息作者', body: '正文作者猜测：不得截断', message });
  assert.equal(parsed.author, ''); messageAssertions++;
  assert.equal(parsed.body, '正文作者猜测：不得截断'); messageAssertions++;
  assert.equal(parsed.atLabel, undefined); messageAssertions++;
}
const parsedTracking = parseMessageEntry({
  key: 'tracking-name',
  type: 'message',
  typeLabel: '字段变更',
  title: '公司名称',
  meta: '吴涛 · 2026-11-29T09:37:19',
  body: '',
  at: '2026-11-29T09:37:19',
  changes: [
    {
      field: 'name',
      label: '公司名称',
      old: '四川智汇某某建设集团有限公司',
      new: '中国智汇某某建设集团有限公司',
    },
    {
      field: 'phone',
      label: '电话',
      old: null,
      new: '028-8601 2000',
    },
  ],
  message: { id: 1668, author_name: '吴涛' },
} as never);
assert.deepEqual(parsedTracking.changes, [
  {
    field: 'name',
    label: '公司名称',
    oldLabel: '四川智汇某某建设集团有限公司',
    newLabel: '中国智汇某某建设集团有限公司',
  },
  {
    field: 'phone',
    label: '电话',
    oldLabel: '空',
    newLabel: '028-8601 2000',
  },
]);
const parsedMessageWithAttachments = parseMessageEntry({
  key: 'message-with-attachments',
  type: 'message',
  typeLabel: '评论',
  title: '附件消息',
  meta: '吴涛 · 2026-11-29T10:00:00',
  body: '请核对资料',
  at: '2026-11-29T10:00:00',
  message: {
    id: 1670,
    author_name: '吴涛',
    attachments: [
      {
        id: 12,
        name: '现场照片.png',
        mimetype: 'image/png',
        file_size: 2048,
        can_download: true,
        download_intent: 'file.download',
      },
      { id: 0, name: 'invalid.json', mimetype: 'application/json' },
    ],
  },
} as never);
assert.deepEqual(parsedMessageWithAttachments.attachments, [
  {
    id: 12,
    name: '现场照片.png',
    mimetype: 'image/png',
    sizeLabel: '2.0 KB',
    typeLabel: 'PNG 图片',
    icon: 'file-image',
  },
]);
console.log(`[professional_collaboration_model_test] PASS message_assertions=${messageAssertions}`);
