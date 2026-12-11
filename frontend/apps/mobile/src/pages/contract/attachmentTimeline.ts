import {
  isAttachmentContinuationConflict, readAnchoredAttachmentContinuation, resolveAttachmentTimelinePaging,
  type AttachmentTimelinePaging,
} from '../../../../../packages/schema/src/attachmentTimelineWire';
import { asDict } from './primaryRecordSource';

type Dict = Record<string, unknown>;
type AttachmentEntry = { id: number; name: string };

const timelineIntent = 'chatter.timeline';
const attachmentScope = 'attachments';

function isOffset(value: unknown): value is number {
  return typeof value === 'number' && Number.isSafeInteger(value) && value >= 0;
}

export function resolveAttachmentTimeline(runtime: Dict, pagingDeclaration?: unknown) {
  const collaboration = asDict(runtime.collaboration);
  const attachments = asDict(collaboration.attachments);
  const timeline = asDict(collaboration.timeline);
  const limit = timeline.page_size;
  const paging = resolveAttachmentTimelinePaging(pagingDeclaration);
  const label = typeof attachments.label === 'string' ? attachments.label.trim() : '';
  if (attachments.enabled !== true || timeline.enabled !== true || timeline.intent !== timelineIntent
    || !paging || !label || !isOffset(limit) || limit < 1 || limit > 120
    || !Array.isArray(timeline.scopes) || !timeline.scopes.includes(attachmentScope)) return null;
  return { limit, label, paging };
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
  target: NonNullable<ReturnType<typeof attachmentTimelineTarget>>, limit: number, offset: number, anchor?: string,
) {
  return {
    intent: timelineIntent,
    params: {
      ...target.scope, model: target.model, res_id: target.id, scope: attachmentScope, limit, offset, include_audit: false,
      ...(anchor ? { attachment_page_anchor: anchor } : {}),
    },
  };
}

export type AttachmentTimelinePage = { entries: AttachmentEntry[]; total: number; next: number | null; anchor?: string };
export function readAttachmentTimelinePage(
  payload: unknown, offset: number, limit: number, previous: AttachmentTimelinePage | null, mode: AttachmentTimelinePaging = 'offset',
): AttachmentTimelinePage {
  const data = asDict(payload);
  const paging = asDict(data.paging);
  const counts = asDict(data.counts);
  const total = counts.attachments;
  if (data.scope !== attachmentScope || data.counts_scope !== 'scope' || !isOffset(total) || counts.total !== total
    || paging.offset !== offset || paging.limit !== limit || !Array.isArray(data.items)) {
    throw new Error('附件列表回执不符合当前读取范围。');
  }
  if (previous ? previous.next !== offset : offset !== 0) {
    throw new Error('附件列表已变化，请重新加载。');
  }
  const end = offset + data.items.length;
  const next = end < total ? end : null;
  const continuation = mode === 'anchored'
    ? readAnchoredAttachmentContinuation(paging, offset, limit, data.items.length, total)
    : null;
  if (mode === 'offset' && (data.items.length !== Math.min(limit, Math.max(0, total - offset))
    || paging.has_more !== (next !== null) || paging.next_offset !== next || (previous && previous.total !== total))) {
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
  return { entries, total, next, ...(continuation ? { anchor: continuation.anchor } : {}) };
}


// Only a rejected continuation can trigger an automatic first-page read.
export async function loadAttachmentTimelinePage(input: {
  target: NonNullable<ReturnType<typeof attachmentTimelineTarget>>;
  policy: { limit: number; paging: AttachmentTimelinePaging };
  previous: AttachmentTimelinePage | null;
  read: (request: ReturnType<typeof attachmentTimelineRequest>) => Promise<unknown>;
  owns: () => boolean;
  onRestart: () => void;
}) {
  const { target, policy, read, owns } = input;
  const offset = input.previous?.next ?? 0;
  const anchor = policy.paging === 'anchored' ? input.previous?.anchor : undefined;
  if (!owns() || input.previous?.next === null) return null;
  if (policy.paging === 'anchored' && offset && !anchor) {
    throw new Error('附件续页缺少分页锚点，请重新加载。');
  }
  async function load(start: number, previous: AttachmentTimelinePage | null, continuation?: string) {
    const response = await read(attachmentTimelineRequest(target, policy.limit, start, continuation));
    return owns() ? readAttachmentTimelinePage(response, start, policy.limit, previous, policy.paging) : null;
  }
  try {
    return await load(offset, input.previous, anchor);
  } catch (error) {
    if (!owns()) return null;
    if (!anchor || !isAttachmentContinuationConflict(error)) throw error;
    input.onRestart();
    return owns() ? load(0, null) : null;
  }
}
