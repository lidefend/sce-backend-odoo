import assert from 'node:assert/strict';
import { test } from 'node:test';
import { readFileSync } from 'node:fs';
import {
  attachmentTimelineRequest, attachmentTimelineTarget, deleteTimelineAttachment, downloadTimelineAttachment,
  loadAttachmentTimelinePage, readAttachmentTimelinePage, resolveAttachmentTimeline, timelineAttachmentDownloadEnabled,
} from '../src/pages/contract/attachmentTimeline';
import { resolveMobileAttachmentUpload, uploadMobileAttachment } from '../src/pages/contract/mobileAttachmentUpload';
import { readAttachmentDeletePolicy } from '../../../packages/schema/src/attachmentDeleteWire';

const timeline = { enabled: true, intent: 'chatter.timeline', scopes: ['activity', 'attachments', 'audit'], page_size: 2 };
const attachments = { enabled: true, label: '附件清单', download: { enabled: false } };
const page = { model: 'payment.request', viewType: 'form' };
const read = {
  operation: 'write', model: page.model, id: 7,
  scope: { company_id: 3, project_id: 11, record_context_id: 29, context: { allowed_company_ids: [3] } },
};

function receipt(ids: number[], offset = 0, total = 3) {
  const end = offset + ids.length;
  return {
    scope: 'attachments', counts_scope: 'scope', counts: { attachments: total, total },
    paging: { offset, limit: 2, next_offset: end < total ? end : null, has_more: end < total },
    items: ids.map(id => ({ type: 'attachment', id, attachment: { id, name: `附件 ${id}`, url: '/legacy', can_download: true } })),
  };
}

test('requires enabled attachment scope and an exact collaboration timeline intent', () => {
  const resolve = (section = timeline, native = attachments) => resolveAttachmentTimeline({
    collaboration: { timeline: section, attachments: native },
  });
  assert.deepEqual(resolve(), { limit: 2, label: '附件清单', paging: 'offset' });
  assert.equal(resolve({ ...timeline, scopes: ['activity', 'audit'] }), null);
  assert.equal(resolve({ ...timeline, enabled: false }), null);
  assert.equal(resolve({ ...timeline, intent: 'file.download' }), null);
  assert.equal(resolve({ ...timeline, page_size: 121 }), null);
  assert.equal(resolve(timeline, { ...attachments, enabled: false }), null);
  assert.equal(resolveAttachmentTimeline({ timeline, attachments }), null);
});

test('only targets the positively identified form record granted by the primary read', () => {
  assert.deepEqual(attachmentTimelineTarget(page, read, 7, 7), { model: 'payment.request', id: 7, scope: read.scope });
  for (const input of [
    { page: { ...page, viewType: 'list' }, read, route: 7, row: 7 },
    { page, read: { ...read, operation: 'create' }, route: 7, row: 7 },
    { page, read: { ...read, model: 'project.task' }, route: 7, row: 7 },
    { page, read, route: 8, row: 7 },
    { page, read, route: 7, row: 8 },
    { page, read, route: 7, row: '7' },
  ]) {
    assert.equal(attachmentTimelineTarget(input.page, input.read, input.route, input.row), null);
  }
});

test('carries the primary record business scope and selects only attachments', () => {
  const target = attachmentTimelineTarget(page, read, 7, 7)!;
  assert.deepEqual(attachmentTimelineRequest(target, 2, 4), {
    intent: 'chatter.timeline',
    params: { ...read.scope, model: 'payment.request', res_id: 7, scope: 'attachments', limit: 2, offset: 4, include_audit: false },
  });
});

test('accepts a complete page and appends its declared successor without exposing file URLs', () => {
  const first = readAttachmentTimelinePage(receipt([5, 4]), 0, 2, null);
  assert.deepEqual(first, { entries: [{ id: 5, name: '附件 5' }, { id: 4, name: '附件 4' }], total: 3, next: 2 });
  const last = readAttachmentTimelinePage(receipt([3], 2), 2, 2, first);
  assert.deepEqual(last, { entries: [...first.entries, { id: 3, name: '附件 3' }], total: 3, next: null });
  assert.deepEqual(readAttachmentTimelinePage(receipt([], 0, 0), 0, 2, null), { entries: [], total: 0, next: null });
});

test('rejects wrong scopes, malformed cursors and rows without an exact attachment identity', () => {
  const data = receipt([5, 4]);
  for (const altered of [
    { ...data, scope: 'all' },
    { ...data, counts_scope: 'page' },
    { ...data, paging: { ...data.paging, offset: 1 } },
    { ...data, paging: { ...data.paging, limit: 3 } },
    { ...data, paging: { ...data.paging, next_offset: 1 } },
    { ...data, paging: { ...data.paging, has_more: false } },
    { ...data, items: [{ ...data.items[0], type: 'message' }, data.items[1]] },
    { ...data, items: [{ ...data.items[0], id: 33 }, data.items[1]] },
  ]) {
    assert.throws(() => readAttachmentTimelinePage(altered, 0, 2, null), /附件列表/);
  }
});

test('requires a restart after live count changes or duplicate entries across pages', () => {
  const first = readAttachmentTimelinePage(receipt([5, 4]), 0, 2, null);
  assert.throws(() => readAttachmentTimelinePage(receipt([4], 2), 2, 2, first), /重新加载/);
  assert.throws(() => readAttachmentTimelinePage(receipt([3, 2], 2, 4), 2, 2, first), /重新加载/);
  assert.throws(() => readAttachmentTimelinePage(receipt([3], 2), 2, 2, null), /重新加载/);
  assert.throws(() => readAttachmentTimelinePage(receipt([5, 5]), 0, 2, null), /重新加载/);
});


const schema = JSON.parse(readFileSync('docs/architecture/unified_page_contract_v2/unified_page_contract_v2.schema.json', 'utf8'));
const published = Object.fromEntries(Object.entries(schema.$defs.attachmentTimelinePagingPolicy.properties)
  .map(([name, value]) => [name, (value as { const: string }).const]));
const contract = { collaboration: { timeline, attachments } };
const anchor = 'a'.repeat(64);
const policy = { limit: 2, paging: 'anchored' as const };
const target = attachmentTimelineTarget(page, read, 7, 7)!;
const deletion = {
  intent: 'chatter.attachment.delete', effect: 'versioned_parent_link', receipt_field: 'parent_record',
  reference_conflict_reason_code: 'ATTACHMENT_IN_USE', relation_scope: 'native_parent_attachment_relations',
  version_check: {
    token_field: '_sc_record_version', request_param: 'if_match', scope: 'same_as_record_read',
    conflict_reason_code: 'RECORD_VERSION_CONFLICT',
    receipt: {
      version_field: 'record_version', version_required: true, fields_param: 'return_fields', fields_required: true,
      record_field: 'record', status_field: 'record_status', available_status: 'available', unavailable_status: 'unavailable',
      field_results: {
        response_field: 'field_results', mapping: 'return_fields_order', included_when_record_status: 'available',
        status_field: 'status', available_status: 'available', omitted_status: 'omitted', reason_field: 'reason',
        reasons: { unavailable: 'field_identity_or_read_access_unavailable', not_projected: 'readable_field_missing_from_projection' },
      },
    },
  },
};
const attached = { id: 5, name: '附件 5', deleteAuthorized: true as const };
const deleted = { result: { attachment_id: 5, deleted: true }, parent_record: { effect: 'attachment_only' } };

test('only retains delete authority from the exact attachment entry and intent', () => {
  const data = receipt([5, 4]);
  Object.assign(data.items[0].attachment, { can_delete: true, delete_intent: deletion.intent });
  Object.assign(data.items[1].attachment, { can_delete: true, delete_intent: 'unlink' });
  assert.deepEqual(readAttachmentTimelinePage(data, 0, 2, null).entries,
    [attached, { id: 4, name: '附件 4' }]);
});

test('only retains download authority with the published intent and enabled transfer', () => {
  const data = receipt([5, 4]);
  Object.assign(data.items[0].attachment, { download_intent: 'file.download' });
  Object.assign(data.items[1].attachment, { download_intent: 'web.content' });
  assert.equal(readAttachmentTimelinePage(data, 0, 2, null).entries[0].downloadAuthorized, true);
  assert.equal(readAttachmentTimelinePage(data, 0, 2, null).entries[1].downloadAuthorized, undefined);
  assert.equal(timelineAttachmentDownloadEnabled({ collaboration: { attachments: { download: { enabled: true, intent: 'file.download' } } } }), true);
  assert.equal(timelineAttachmentDownloadEnabled({ collaboration: { attachments } }), false);
});

test('downloads the approved attachment by ID in the current scope and ignores returned URLs', async () => {
  const result = await downloadTimelineAttachment({
    target, attachment: { ...attached, downloadAuthorized: true }, owns: () => true,
    request: async input => {
      assert.deepEqual(input, { intent: 'file.download', params: { ...target.scope, id: 5, model: page.model, res_id: 7 } });
      return { id: 5, name: '../证明.pdf', datas: 'QQ==', mimetype: 'application/pdf', url: '/legacy' };
    },
  });
  assert.deepEqual(result, { name: '.._证明.pdf', datas: 'QQ==', mimetype: 'application/pdf' });
});

test('ignores expired download receipts and rejects wrong identity or missing file bytes', async () => {
  const file = { id: 5, name: '证明.pdf', datas: 'QQ==', mimetype: 'application/pdf' };
  let active = true;
  const input = { target, attachment: { ...attached, downloadAuthorized: true as const }, owns: () => active };
  assert.equal(await downloadTimelineAttachment({
    ...input, request: async () => { active = false; return file; },
  }), null);
  active = true;
  for (const patch of [{ id: 4 }, { datas: '', url: '/legacy' }, { datas: 'invalid!' }]) {
    await assert.rejects(downloadTimelineAttachment({ ...input, request: async () => ({ ...file, ...patch }) }), /文件内容/);
  }
  assert.equal((await downloadTimelineAttachment({
    ...input, request: async () => ({ ...file, datas: '', type: 'binary' }),
  }))?.datas, '');
});

test('deletes on the original business scope with the current parent version and declared return fields', async () => {
  const calls: Parameters<Parameters<typeof deleteTimelineAttachment>[0]['request']>[0][] = [];
  const result = await deleteTimelineAttachment({
    target, attachment: attached, policy: readAttachmentDeletePolicy(deletion), owns: () => true, canDispatch: () => true,
    request: async input => {
      calls.push(input);
      return input.intent === 'api.data' ? { records: [{ id: 7, _sc_record_version: 'row:current' }] } : deleted;
    },
  });
  assert.deepEqual(result, { effect: 'attachment_only' });
  assert.deepEqual(calls, [
    { intent: 'api.data', params: { ...target.scope, op: 'read', model: page.model, ids: [7], fields: ['id', '_sc_record_version'] } },
    { intent: deletion.intent, context: target.scope.context, params: {
      ...target.scope, model: page.model, res_id: 7, attachment_id: 5, if_match: 'row:current', return_fields: ['id'],
    } },
  ]);
});

test('a revoked timeline row cannot delete after a pending version read', async () => {
  let writable = true;
  const result = await deleteTimelineAttachment({
    target, attachment: attached, policy: readAttachmentDeletePolicy(deletion), owns: () => true, canDispatch: () => writable,
    request: async input => {
      assert.equal(input.intent, 'api.data');
      writable = false;
      return { records: [{ id: 7, _sc_record_version: 'row:current' }] };
    },
  });
  assert.equal(result, null);
});

test('refreshes the version on conflict and never repeats the deletion', async () => {
  const intents: string[] = [];
  await assert.rejects(deleteTimelineAttachment({
    target, attachment: attached, policy: readAttachmentDeletePolicy(deletion), owns: () => true, canDispatch: () => true,
    request: async ({ intent }) => {
      intents.push(intent);
      if (intent === deletion.intent) throw Object.assign(new Error('changed'), { reason_code: 'RECORD_VERSION_CONFLICT' });
      return { records: [{ id: 7, _sc_record_version: `row:${intents.length}` }] };
    },
  }), /重新确认/);
  assert.deepEqual(intents, ['api.data', deletion.intent, 'api.data']);
});

function guardedReceipt(ids: number[], offset: number, total: number) {
  const response = receipt(ids, offset, total);
  return { ...response, paging: { ...response.paging,
    ...(response.paging.has_more ? { next_attachment_page_anchor: anchor } : {}),
  } };
}

test('validates the published policy and accepts changes behind an unchanged attachment prefix', () => {
  assert.deepEqual(resolveAttachmentTimeline(contract, published), { ...policy, label: '附件清单' });
  assert.equal(resolveAttachmentTimeline(contract, { ...published, changed_action: 'append' }), null);
  assert.throws(() => readAttachmentTimelinePage(receipt([6, 9], 0, 4), 0, 2, null, 'anchored'), /分页契约/);
  const first = readAttachmentTimelinePage(guardedReceipt([6, 9], 0, 4), 0, 2, null, 'anchored');
  assert.equal(first.anchor, anchor);
  const expanded = readAttachmentTimelinePage(guardedReceipt([8, 7], 2, 5), 2, 2, first, 'anchored');
  assert.deepEqual(expanded.entries.map(row => row.id), [6, 9, 8, 7]);
  assert.equal(expanded.total, 5);
  const shortened = readAttachmentTimelinePage(guardedReceipt([], 2, 2), 2, 2, first, 'anchored');
  assert.equal(shortened.next, null);
  assert.equal(shortened.anchor, undefined);
  assert.throws(() => readAttachmentTimelinePage(guardedReceipt([9, 7], 2, 4), 2, 2, first, 'anchored'), /重新加载/);
});

test('a continuation conflict restarts exactly once and replaces the consumed prefix', async () => {
  const conflict = Object.assign(new Error('prefix changed'), { code: 409, reason_code: 'ATTACHMENT_PAGE_CHANGED' });
  const first = readAttachmentTimelinePage(guardedReceipt([6, 9], 0, 4), 0, 2, null, 'anchored');
  const calls: unknown[] = [];
  let restarts = 0;
  const result = await loadAttachmentTimelinePage({
    target, policy, previous: first, owns: () => true, onRestart: () => { restarts += 1; },
    read: async request => {
      calls.push(request.params);
      if (request.params.offset) throw conflict;
      return guardedReceipt([7, 6], 0, 4);
    },
  });
  assert.equal(restarts, 1);
  assert.deepEqual(calls, [attachmentTimelineRequest(target, 2, 2, anchor).params, attachmentTimelineRequest(target, 2, 0).params]);
  assert.deepEqual(result?.entries.map(row => row.id), [7, 6]);

  calls.length = 0;
  await assert.rejects(loadAttachmentTimelinePage({
    target, policy, previous: first, owns: () => true, onRestart: () => {},
    read: async request => { calls.push(request.params.offset); throw conflict; },
  }), error => error === conflict);
  assert.deepEqual(calls, [2, 0], 'the restart must not itself retry on a conflict');
});

test('a displaced continuation cannot restart or publish under a new scope', async () => {
  const first = readAttachmentTimelinePage(guardedReceipt([6, 9], 0, 4), 0, 2, null, 'anchored');
  let owns = true;
  let restarts = 0;
  const result = await loadAttachmentTimelinePage({
    target, policy, previous: first, owns: () => owns, onRestart: () => { restarts += 1; },
    read: async () => {
      owns = false;
      throw Object.assign(new Error('stale scope'), { code: 409, reason_code: 'ATTACHMENT_PAGE_CHANGED' });
    },
  });
  assert.equal(result, null);
  assert.equal(restarts, 0);
});


const uploadDeclaration = {
  intent: 'file.upload', effect: 'versioned_parent_link', receipt_field: 'parent_record',
  field: 'attachment_ids', version_policy: 'recordVersionPolicy',
};
const uploadRuntime = {
  collaboration: { attachments: { ...attachments,
    upload: { enabled: true, intent: 'file.upload', max_bytes: 8, accepted_types: ['text/*'] } } },
  recordVersionPolicy: {
    ...Object.fromEntries(Object.entries(schema.$defs.recordVersionPolicy.properties)
      .filter(([, value]) => Object.hasOwn(value as object, 'const'))
      .map(([key, value]) => [key, (value as { const: unknown }).const])),
    receipt: deletion.version_check.receipt,
    conflict_message: '父记录已更新',
  },
};
const linkedUpload = resolveMobileAttachmentUpload(uploadRuntime, uploadDeclaration)!;
const localFile = { name: 'fixture.txt', size: 4, mimetype: 'Text/Plain; charset=utf-8', readBase64: async () => 'ZGF0YQ==' };

test('requires effective attachment upload and the precise parent policy', () => {
  assert.equal(linkedUpload?.effect, 'versioned_parent_link');
  assert.equal(resolveMobileAttachmentUpload(uploadRuntime, undefined), null);
  assert.equal(resolveMobileAttachmentUpload(uploadRuntime, { ...uploadDeclaration, field: 'file_ids' }), null);
  assert.equal(resolveMobileAttachmentUpload(contract, uploadDeclaration), null);
  assert.equal(resolveMobileAttachmentUpload({ collaboration: uploadRuntime.collaboration }, uploadDeclaration), null);
});

test('carries the official read scope and consumes each versioned upload receipt', async () => {
  const calls: Array<Parameters<Parameters<typeof uploadMobileAttachment>[0]['request']>[0]> = [];
  const state = { token: null as string | null, uploads: 0 };
  const request: Parameters<typeof uploadMobileAttachment>[0]['request'] = async (call) => {
    calls.push(call);
    if (call.intent === 'api.data') return { records: [{ id: 7, _sc_record_version: 'row:start' }] };
    state.uploads += 1;
    return { id: state.uploads, name: localFile.name, model: target.model, res_id: 7, parent_record: {
      effect: 'versioned_parent_link', record_version: `row:${state.uploads}`, record_status: 'available',
      record: { id: 7 }, field_results: [{ status: 'available' }],
    } };
  };
  for (let index = 0; index < 2; index += 1) {
    await uploadMobileAttachment({ target, policy: linkedUpload, file: localFile, token: state.token,
      rememberVersion: token => { state.token = token; }, owns: () => true, request });
  }
  assert.deepEqual(calls.map(call => call.intent), ['api.data', 'file.upload', 'file.upload']);
  assert.deepEqual(calls[0].params, { ...target.scope, model: target.model, op: 'read', ids: [7], fields: ['id', '_sc_record_version'] });
  assert.deepEqual(calls.slice(1).map(call => call.params.if_match), ['row:start', 'row:1']);
  assert.deepEqual(calls[2], { intent: 'file.upload', context: target.scope.context, params: {
    ...target.scope, model: target.model, res_id: 7, name: localFile.name, mimetype: 'text/plain', data: 'ZGF0YQ==',
    if_match: 'row:1', return_fields: ['id'],
  } });
  assert.equal(state.token, 'row:2');
});

test('a version conflict refreshes once and requires another intentional selection', async () => {
  const events: string[] = [];
  await assert.rejects(uploadMobileAttachment({
    target, policy: linkedUpload, file: localFile, token: 'row:stale', owns: () => true,
    rememberVersion: token => { events.push(String(token)); },
    request: async ({ intent }) => {
      events.push(intent);
      if (intent === 'file.upload') throw Object.assign(new Error('conflict'), { reason_code: 'RECORD_VERSION_CONFLICT' });
      return { records: [{ id: 7, _sc_record_version: 'row:fresh' }] };
    },
  }), /重新选择附件/);
  assert.deepEqual(events, ['file.upload', 'null', 'api.data', 'row:fresh']);
});

test('checks bounds and access before encoding and avoids parent version operations for attachment-only', async () => {
  const policy = resolveMobileAttachmentUpload(uploadRuntime, {
    intent: 'file.upload', effect: 'attachment_only', receipt_field: 'parent_record',
  })!;
  let sent = 0;
  const input: Parameters<typeof uploadMobileAttachment>[0] = {
    target, policy, file: localFile, token: 'row:steady', owns: () => true,
    rememberVersion: () => assert.fail('attachment-only must leave parent version alone'),
    request: async ({ intent, params }) => {
      sent += 1;
      assert.equal(intent, 'file.upload');
      assert.equal('return_fields' in params || 'if_match' in params, false);
      return { id: 1, model: target.model, res_id: 7, name: localFile.name, parent_record: { effect: 'attachment_only' } };
    },
  };
  const skip = () => assert.fail('an invalid file must not be read');
  await assert.rejects(uploadMobileAttachment({ ...input, file: { ...localFile, size: 9, readBase64: skip } }), /大小/);
  await assert.rejects(uploadMobileAttachment({ ...input, file: { ...localFile, mimetype: 'image/png', readBase64: skip } }), /类型/);
  await assert.rejects(uploadMobileAttachment({ ...input, file: { ...localFile, size: 1 } }), /文件内容/);
  assert.equal(await uploadMobileAttachment({ ...input, owns: () => false }), null);
  assert.equal((await uploadMobileAttachment(input))?.id, 1);
  let owned = true;
  const lateFile = { ...localFile, readBase64: async () => { owned = false; return 'ZGF0YQ=='; } };
  assert.equal(await uploadMobileAttachment({ ...input, file: lateFile, owns: () => owned }), null);
  assert.equal(sent, 1);
});
