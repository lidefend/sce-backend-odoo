import { asDict } from './primaryRecordSource';

type Dict = Record<string, unknown>;
type AttachmentEntry = { id: number; name: string };

const timelineIntent = 'chatter.timeline';
const attachmentScope = 'attachments';

function isOffset(value: unknown): value is number {
  return typeof value === 'number' && Number.isSafeInteger(value) && value >= 0;
}

export function resolveAttachmentTimeline(runtime: Dict) {
  const collaboration = asDict(runtime.collaboration);
  const attachments = asDict(collaboration.attachments);
  const timeline = asDict(collaboration.timeline);
  const limit = timeline.page_size;
  const label = typeof attachments.label === 'string' ? attachments.label.trim() : '';
  if (attachments.enabled !== true || timeline.enabled !== true || timeline.intent !== timelineIntent
    || !label || !isOffset(limit) || limit < 1 || limit > 120
    || !Array.isArray(timeline.scopes) || !timeline.scopes.includes(attachmentScope)) return null;
  return { limit, label };
}

export function attachmentTimelineTarget(
  page: Dict, read: { operation: string; model: unknown; id: number; scope: Dict } | null,
  currentId: number, rowId: unknown,
) {
  const model = page.model;
  if (page.viewType !== 'form' || typeof model !== 'string' || !model || read?.operation !== 'write'
    || model !== read.model || !isOffset(read.id) || !read.id || read.id !== currentId || read.id !== rowId) return null;
  return { model, id: read.id, scope: read.scope };
}

export function attachmentTimelineRequest(
  target: NonNullable<ReturnType<typeof attachmentTimelineTarget>>, limit: number, offset: number,
) {
  return {
    intent: timelineIntent,
    params: { ...target.scope, model: target.model, res_id: target.id, scope: attachmentScope, limit, offset, include_audit: false },
  };
}

export type AttachmentTimelinePage = { entries: AttachmentEntry[]; total: number; next: number | null };
export function readAttachmentTimelinePage(
  payload: unknown, offset: number, limit: number, previous: AttachmentTimelinePage | null,
): AttachmentTimelinePage {
  const data = asDict(payload);
  const paging = asDict(data.paging);
  const counts = asDict(data.counts);
  const total = counts.attachments;
  if (data.scope !== attachmentScope || data.counts_scope !== 'scope' || !isOffset(total) || counts.total !== total
    || paging.offset !== offset || paging.limit !== limit || !Array.isArray(data.items)) {
    throw new Error('附件列表回执不符合当前读取范围。');
  }
  const end = offset + data.items.length;
  const next = end < total ? end : null;
  if (data.items.length !== Math.min(limit, Math.max(0, total - offset))
    || paging.has_more !== (next !== null) || paging.next_offset !== next
    || (previous ? previous.next !== offset || previous.total !== total : offset !== 0)) {
    throw new Error('附件列表已变化，请重新加载。');
  }
  const entries = previous ? [...previous.entries] : [];
  const seen = new Set(entries.map(entry => entry.id));
  for (const item of data.items) {
    const row = asDict(item);
    const attachment = asDict(row.attachment);
    const id = attachment.id;
    if (row.type !== 'attachment' || !isOffset(id) || !id || row.id !== id || typeof attachment.name !== 'string') {
      throw new Error('附件列表回执缺少有效的附件身份。');
    }
    if (seen.has(id)) throw new Error('附件列表已变化，请重新加载。');
    seen.add(id);
    entries.push({ id, name: attachment.name.trim() || '未命名附件' });
  }
  return { entries, total, next };
}
