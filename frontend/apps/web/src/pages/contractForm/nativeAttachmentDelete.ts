import {
  inspectRecordWriteReceipt, inspectRecordWriteReceiptDeclaration,
} from '../../../../../packages/schema/src/recordWriteWire';
import { deleteChatterAttachment } from '../../api/chatter';
import { ApiError } from '../../api/client';
import { readRecord } from '../../api/data';
import {
  attachmentParentReturnFields, captureAttachmentMutationScope, createNativeAttachmentVersions, type NativeAttachmentVersions,
} from './nativeAttachmentVersion';

type DeleteEffect = 'attachment_only' | 'parent_link' | 'versioned_parent_link';
type DeleteTarget = Pick<Parameters<typeof deleteChatterAttachment>[0], 'intent' | 'model' | 'res_id' | 'attachment_id'>;
type DeletePolicy = { effect: DeleteEffect; version?: { tokenField: string; conflictReasonCode: string } };

function object(value: unknown) {
  return value && typeof value === 'object' && !Array.isArray(value) ? value as Record<string, unknown> : {};
}

function deletionPolicy(raw: unknown): DeletePolicy {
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

export type PrepareNativeAttachmentDelete = (target: DeleteTarget) =>
  (ownsOperation: () => boolean, canDispatch?: () => boolean) => Promise<{ effect: DeleteEffect; warning?: string } | null>;

export function createNativeAttachmentDelete(options: {
  declaration: () => unknown;
  readContext: () => Record<string, unknown>;
  surface: () => string;
  versions?: NativeAttachmentVersions;
  read?: typeof readRecord;
  write?: typeof deleteChatterAttachment;
}): PrepareNativeAttachmentDelete {
  const read = options.read ?? readRecord;
  const write = options.write ?? deleteChatterAttachment;
  const versions = options.versions ?? createNativeAttachmentVersions();
  const invalidVersion = '无法读取当前父记录版本，请重新加载后再删除。';

  return target => {
    const initial = captureAttachmentMutationScope(options);
    const { effect, version } = deletionPolicy(initial.declaration);
    const { res_id: id, attachment_id: attachmentId } = target;

    return async (ownsOperation, canDispatch = () => true) => {
      const ownsWrite = () => ownsOperation() && initial.isCurrent();
      if (!ownsWrite() || !canDispatch()) return null;
      const operation = versions.begin(initial, target);
      try {
        const previous = version ? await operation.readVersion(read, version.tokenField, ownsWrite, invalidVersion) : null;
        if (!ownsWrite() || !operation.current() || !canDispatch() || (version && !previous)) return null;
        let receipt: Awaited<ReturnType<typeof write>>;
        try {
          receipt = await write({ ...target, context: initial.context,
            ...(previous ? { if_match: previous, return_fields: [...attachmentParentReturnFields] } : {}),
          });
        } catch (error) {
          operation.forget();
          if (version && error instanceof ApiError && error.reasonCode === version.conflictReasonCode && ownsWrite()) {
            try {
              if (!await operation.readVersion(read, version.tokenField, ownsWrite, invalidVersion)) return null;
            } catch {
              throw new Error('父记录已更新，但暂无法重新读取。请重新加载后再删除。');
            }
            throw new Error('父记录已更新，已重新读取。请核对附件后重新确认删除。');
          }
          throw error;
        }
        if (receipt?.result?.deleted !== true || receipt.result.attachment_id !== attachmentId) {
          operation.forget();
          throw new Error('附件删除结果待核对，请刷新附件列表。');
        }
        const parent = receipt.parent_record;
        if (parent?.effect === 'attachment_only' && Object.keys(parent).length === 1) {
          return ownsWrite() ? { effect: 'attachment_only' } : null;
        }
        operation.forget();
        if (!ownsWrite()) return null;
        if (effect === 'parent_link' && parent?.effect === effect && Object.keys(parent).length === 1) return { effect };
        if (version && previous && parent?.effect === effect) {
          const projection = inspectRecordWriteReceipt({ ...parent, ids: [id] }, id, previous, attachmentParentReturnFields);
          if (projection.kind === 'available') {
            operation.remember(version.tokenField, projection.token);
            return { effect };
          }
        }
        return { effect, warning: '附件已删除，父记录回执需要核对，请重新加载表单。' };
      } finally {
        operation.release();
      }
    };
  };
}
