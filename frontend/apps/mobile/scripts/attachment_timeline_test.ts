import assert from 'node:assert/strict';
import { test } from 'node:test';
import {
  attachmentTimelineRequest, attachmentTimelineTarget, readAttachmentTimelinePage, resolveAttachmentTimeline,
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
  assert.deepEqual(resolve(), { limit: 2, label: '附件清单' });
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
