const policy = {
  intent: 'chatter.timeline',
  scope: 'attachments',
  order: 'effective_creation_time_desc_id_desc',
  anchor_param: 'attachment_page_anchor',
  next_anchor_field: 'next_attachment_page_anchor',
  changed_reason_code: 'ATTACHMENT_PAGE_CHANGED',
  changed_action: 'reload_first_page',
} as const;

type Dict = Record<string, unknown>;
export type AttachmentTimelinePaging = 'offset' | 'anchored';
export type AttachmentContinuation = { offset: number; anchor: string };

function object(value: unknown): Dict {
  return value && typeof value === 'object' && !Array.isArray(value) ? value as Dict : {};
}

export function resolveAttachmentTimelinePaging(declaration: unknown): AttachmentTimelinePaging | null {
  if (declaration === undefined) return 'offset';
  const value = object(declaration);
  return Object.keys(value).length === Object.keys(policy).length
    && Object.entries(policy).every(([key, expected]) => value[key] === expected) ? 'anchored' : null;
}

export function readAnchoredAttachmentContinuation(
  paging: unknown, offset: number, limit: number, rowCount: number, total: number,
): AttachmentContinuation | null {
  const value = object(paging);
  const end = offset + rowCount;
  const next = end < total ? end : null;
  const anchor = value[policy.next_anchor_field];
  if (!Number.isSafeInteger(total) || total < offset || value.offset !== offset || value.limit !== limit
    || rowCount !== Math.min(limit, total - offset) || value.has_more !== (next !== null) || value.next_offset !== next
    || (next !== null ? typeof anchor !== 'string' || !/^[0-9a-f]{64}$/.test(anchor) : anchor !== undefined)) {
    throw new Error('附件列表回执与分页契约不一致，请重新加载。');
  }
  return next === null ? null : { offset: next, anchor: anchor as string };
}

export function isAttachmentContinuationConflict(error: unknown): boolean {
  const value = object(error);
  return (value.status ?? value.code) === 409
    && (value.reasonCode ?? value.reason_code) === policy.changed_reason_code;
}
