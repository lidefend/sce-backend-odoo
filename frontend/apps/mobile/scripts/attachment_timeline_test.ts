import assert from 'node:assert/strict';
import { test } from 'node:test';
import { readFileSync } from 'node:fs';
import {
  attachmentTimelineRequest, attachmentTimelineTarget, loadAttachmentTimelinePage, readAttachmentTimelinePage, resolveAttachmentTimeline,
} from '../src/pages/contract/attachmentTimeline';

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
