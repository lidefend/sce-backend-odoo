import { attachmentParentReturnFields } from './attachmentDeleteWire';
import { inspectRecordWriteReceipt } from './recordWriteWire';

export type UploadEffect = 'attachment_only' | 'parent_link' | 'versioned_parent_link';
export type AttachmentUploadResult = { id: number; name: string; effect?: UploadEffect; warning?: string };

function resolveUploadPolicy(value: unknown): { effect: UploadEffect | undefined; field?: string } | undefined {
  if (value === undefined) return undefined;
  if (value && typeof value === 'object' && !Array.isArray(value)) {
    const policy = value as Record<string, unknown>;
    if (policy.intent === 'file.upload' && policy.receipt_field === 'parent_record') {
      if (policy.effect === 'attachment_only' && policy.field === undefined && policy.version_policy === undefined) {
        return { effect: policy.effect };
      }
      if (policy.field === 'attachment_ids') {
        if (policy.effect === 'parent_link' && policy.version_policy === undefined) {
          return { effect: policy.effect, field: policy.field };
        }
        if (policy.effect === 'versioned_parent_link' && policy.version_policy === 'recordVersionPolicy') {
          return { effect: policy.effect, field: policy.field };
        }
      }
    }
  }
  throw new Error('当前表单的附件上传协议无效，请重新加载。');
}

export function resolveUploadEffect(value: unknown): UploadEffect | undefined {
  return resolveUploadPolicy(value)?.effect;
}

export function resolveUploadField(value: unknown): string | undefined {
  return resolveUploadPolicy(value)?.field;
}

export function readAttachmentUploadReceipt(receipt: unknown, model: string, recordId: number,
  effect: UploadEffect | undefined, previous: string | null,
): AttachmentUploadResult & { token?: string } {
  const data = receipt as { id?: number; name?: string; model?: string; res_id?: number;
    parent_record?: Record<string, unknown> } | null;
  if (typeof data?.id !== 'number' || !Number.isSafeInteger(data.id) || data.id <= 0
    || data.model !== model || data.res_id !== recordId || typeof data.name !== 'string') {
    throw new Error('附件上传回执与目标记录不一致，请核对附件列表。');
  }
  const result = { id: data.id, name: data.name, effect };
  if (!effect) return result;
  const parent = data.parent_record;
  if (effect === 'versioned_parent_link') {
    const projection = parent?.effect === effect && previous
      ? inspectRecordWriteReceipt({ ...parent, ids: [recordId] }, recordId, previous, attachmentParentReturnFields)
      : null;
    return projection?.kind === 'available' ? { ...result, token: projection.token }
      : { ...result, warning: '附件已上传，无法核对父记录的新版本，请重新加载。' };
  }
  if (parent?.effect !== effect || parent.record_version !== undefined) {
    return { ...result, warning: '附件已上传，父记录回执与上传协议不一致。' };
  }
  return result;
}
