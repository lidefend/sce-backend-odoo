import {
  isAttachmentContinuationConflict, readAnchoredAttachmentContinuation, resolveAttachmentTimelinePaging,
  type AttachmentTimelinePaging,
} from '../../../../../packages/schema/src/attachmentTimelineWire';
import { asDict } from './primaryRecordSource';
import {
  attachmentDeleteIntent, attachmentParentReturnFields, canDeleteNativeAttachment, readAttachmentDeleteReceipt,
  type AttachmentDeletePolicy,
} from '../../../../../packages/schema/src/attachmentDeleteWire';
import { isRecordRowVersion } from '../../../../../packages/schema/src/recordWriteWire';

type Dict = Record<string, unknown>;
export type AttachmentEntry = { id: number; name: string; deleteAuthorized?: true; downloadAuthorized?: true };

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
    entries.push({ id, name: attachment.name.trim() || '未命名附件',
      ...(canDeleteNativeAttachment(attachment) ? { deleteAuthorized: true } : {}),
      ...(attachment.can_download === true && attachment.download_intent === 'file.download' ? { downloadAuthorized: true } : {}) });
  }
  return { entries, total, next, ...(continuation ? { anchor: continuation.anchor } : {}) };
}

type AttachmentRecordTarget = NonNullable<ReturnType<typeof attachmentTimelineTarget>>;
type AttachmentRequest = (request: { intent: string; params: Dict; context?: Dict }) => Promise<unknown>;

export async function readAttachmentParentVersion(
  target: AttachmentRecordTarget, field: string, owns: () => boolean, request: AttachmentRequest,
) {
  const result = asDict(await request({
    intent: 'api.data',
    params: { ...target.scope, op: 'read', model: target.model, ids: [target.id], fields: ['id', field] },
  }));
  if (!owns()) return null;
  const rows = result.records;
  const record = Array.isArray(rows) && rows.length === 1 ? asDict(rows[0]) : {};
  const token = record[field];
  if (record.id !== target.id || !isRecordRowVersion(token)) throw new Error('无法读取父记录版本，请重新加载。');
  return token;
}

export async function deleteTimelineAttachment(input: {
  target: AttachmentRecordTarget;
  attachment: AttachmentEntry;
  policy: AttachmentDeletePolicy;
  owns: () => boolean;
  canDispatch: () => boolean;
  request: AttachmentRequest;
}) {
  const { target, attachment, policy, owns, canDispatch, request } = input;
  const version = policy.version;
  const scope = target.scope;
  const context = asDict(scope.context);
  if (attachment.deleteAuthorized !== true || !owns() || !canDispatch()) return null;
  const previous = version ? await readAttachmentParentVersion(target, version.tokenField, owns, request) : null;
  if (!owns() || !canDispatch() || (version && !previous)) return null;
  let reply: unknown;
  try {
    reply = await request({
      intent: attachmentDeleteIntent, context,
      params: { ...scope, model: target.model, res_id: target.id, attachment_id: attachment.id,
        ...(previous ? { if_match: previous, return_fields: [...attachmentParentReturnFields] } : {}) },
    });
  } catch (error) {
    if (version && asDict(error).reason_code === version.conflictReasonCode && owns()) {
      try {
        if (!await readAttachmentParentVersion(target, version.tokenField, owns, request)) return null;
      } catch {
        throw new Error('父记录已更新，但暂无法重新读取。请重新加载后再删除。');
      }
      throw new Error('父记录已更新，已重新读取。请核对附件后重新确认删除。');
    }
    throw error;
  }
  return owns() ? readAttachmentDeleteReceipt(reply, policy, target.id, attachment.id, previous) : null;
}

export function timelineAttachmentDownloadEnabled(runtime: Dict) {
  const download = asDict(asDict(asDict(runtime.collaboration).attachments).download);
  return download.enabled === true && download.intent === 'file.download';
}

export async function downloadTimelineAttachment(input: {
  target: NonNullable<ReturnType<typeof attachmentTimelineTarget>>;
  attachment: AttachmentEntry;
  owns: () => boolean;
  request: (request: { intent: string; params: Dict }) => Promise<unknown>;
}) {
  const { target, attachment, request, owns } = input;
  if (attachment.downloadAuthorized !== true || !owns()) return null;
  const result = asDict(await request({
    intent: 'file.download',
    params: { ...target.scope, model: target.model, res_id: target.id, id: attachment.id },
  }));
  if (!owns()) return null;
  if (result.id !== attachment.id || typeof result.name !== 'string' || typeof result.datas !== 'string'
    || (result.datas ? result.datas.length % 4 || !/^[A-Za-z0-9+/]+={0,2}$/.test(result.datas) : result.type !== 'binary')
    || typeof result.mimetype !== 'string' || !result.mimetype.trim()) {
    throw new Error('附件回执缺少匹配的文件内容，无法下载。');
  }
  return { name: (result.name.trim() || attachment.name).replace(/[\\/\u0000-\u001f\u007f]/g, '_'),
    mimetype: result.mimetype, datas: result.datas };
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
