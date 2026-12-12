import { inspectRecordWriteReceipt, inspectRecordWriteReceiptDeclaration } from './recordWriteWire';

export const attachmentDeleteIntent = 'chatter.attachment.delete';
export const attachmentParentReturnFields = ['id'] as const;

export type AttachmentDeleteEffect = 'attachment_only' | 'parent_link' | 'versioned_parent_link';
export type AttachmentDeletePolicy = { effect: AttachmentDeleteEffect; version?: { tokenField: string; conflictReasonCode: string } };

function object(value: unknown) {
  return value && typeof value === 'object' && !Array.isArray(value) ? value as Record<string, unknown> : {};
}

export function readAttachmentDeletePolicy(raw: unknown): AttachmentDeletePolicy {
  const policy = object(raw);
  const { effect, version_check: version } = policy;
  const fail = () => new Error('当前表单缺少有效的附件删除协议，请重新加载。');
  if (policy.intent !== 'chatter.attachment.delete' || policy.receipt_field !== 'parent_record'
    || policy.reference_conflict_reason_code !== 'ATTACHMENT_IN_USE') throw fail();
  if (effect === 'attachment_only' && policy.relation_scope === undefined && version === undefined) return { effect };
  if (policy.relation_scope !== 'native_parent_attachment_relations') throw fail();
  if (effect === 'parent_link' && version === undefined) return { effect };
  const check = object(version);
  if (effect !== 'versioned_parent_link' || check.token_field !== '_sc_record_version' || check.request_param !== 'if_match'
    || check.scope !== 'same_as_record_read' || check.conflict_reason_code !== 'RECORD_VERSION_CONFLICT'
    || inspectRecordWriteReceiptDeclaration(check.receipt)) throw fail();
  return { effect, version: { tokenField: check.token_field, conflictReasonCode: check.conflict_reason_code } };
}

export function canDeleteNativeAttachment(attachment: unknown) {
  const item = object(attachment);
  return item.can_delete === true && item.delete_intent === attachmentDeleteIntent
    && typeof item.id === 'number' && Number.isSafeInteger(item.id) && item.id > 0;
}

export function readAttachmentDeleteReceipt(receipt: unknown, policy: AttachmentDeletePolicy,
  recordId: number, attachmentId: number, previous: string | null,
): { effect: AttachmentDeleteEffect; token?: string; warning?: string } {
  const data = object(receipt);
  const result = object(data.result);
  if (result.deleted !== true || result.attachment_id !== attachmentId) {
    throw new Error('附件删除结果待核对，请刷新附件列表。');
  }
  const parent = object(data.parent_record);
  if (parent.effect === 'attachment_only' && Object.keys(parent).length === 1) return { effect: 'attachment_only' };
  if (policy.effect === 'parent_link' && parent.effect === policy.effect && Object.keys(parent).length === 1) {
    return { effect: policy.effect };
  }
  if (policy.version && previous && parent.effect === policy.effect) {
    const projection = inspectRecordWriteReceipt({ ...parent, ids: [recordId] }, recordId, previous, attachmentParentReturnFields);
    if (projection.kind === 'available') return { effect: policy.effect, token: projection.token };
  }
  return { effect: policy.effect, warning: '附件已删除，父记录回执需要核对，请重新加载表单。' };
}
