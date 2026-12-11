import {
  inspectRecordWriteReceipt, inspectRecordWriteReceiptDeclaration, isRecordRowVersion,
} from '../../../../../packages/schema/src/recordWriteWire';
import { deleteChatterAttachment } from '../../api/chatter';
import { ApiError } from '../../api/client';
import { readRecord } from '../../api/data';
import { canonicalIntentRequestValue } from '../../api/intentRequestIdentity';
import { currentContextEpoch } from '../../app/contextEpoch';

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
  read?: typeof readRecord;
  write?: typeof deleteChatterAttachment;
}): PrepareNativeAttachmentDelete {
  const read = options.read ?? readRecord;
  const write = options.write ?? deleteChatterAttachment;
  const returnFields = ['id'];

  function scope() {
    const context = canonicalIntentRequestValue(options.readContext()) as Record<string, unknown>;
    const declaration = options.declaration();
    return { context, declaration, identity: JSON.stringify([
      options.surface(), currentContextEpoch(), context, canonicalIntentRequestValue(declaration),
    ]) };
  }

  return target => {
    const initial = scope();
    const { effect, version } = deletionPolicy(initial.declaration);
    const { model, res_id: id, attachment_id: attachmentId } = target;

    return async (ownsOperation, canDispatch = () => true) => {
      const ownsWrite = () => ownsOperation() && initial.identity === scope().identity;
      if (!ownsWrite() || !canDispatch()) return null;
      async function readParentVersion(tokenField: string) {
        const { records } = await read({ model, ids: [id], fields: ['id', tokenField], context: initial.context });
        if (!ownsWrite()) return null;
        const row = records?.[0];
        const token = row?.[tokenField];
        if (records?.length !== 1 || row?.id !== id || !isRecordRowVersion(token)) {
          throw new Error('无法读取当前父记录版本，请重新加载后再删除。');
        }
        return token;
      }

      const previous = version ? await readParentVersion(version.tokenField) : null;
      if (!ownsWrite() || !canDispatch() || (version && !previous)) return null;
      let receipt: Awaited<ReturnType<typeof write>>;
      try {
        receipt = await write({ ...target, context: initial.context,
          ...(previous ? { if_match: previous, return_fields: returnFields } : {}),
        });
      } catch (error) {
        if (version && error instanceof ApiError && error.reasonCode === version.conflictReasonCode && ownsWrite()) {
          try {
            if (!await readParentVersion(version.tokenField)) return null;
          } catch {
            throw new Error('父记录已更新，但暂无法重新读取。请重新加载后再删除。');
          }
          throw new Error('父记录已更新，已重新读取。请核对附件后重新确认删除。');
        }
        throw error;
      }
      if (!ownsWrite()) return null;
      if (receipt?.result?.deleted !== true || receipt.result.attachment_id !== attachmentId) {
        throw new Error('附件删除结果待核对，请刷新附件列表。');
      }
      const parent = receipt.parent_record;
      if (parent?.effect === 'attachment_only' && Object.keys(parent).length === 1) return { effect: 'attachment_only' };
      if (effect === 'parent_link' && parent?.effect === effect && Object.keys(parent).length === 1) return { effect };
      if (previous && parent?.effect === effect
        && inspectRecordWriteReceipt({ ...parent, ids: [id] }, id, previous, returnFields).kind === 'available') return { effect };
      return { effect, warning: '附件已删除，父记录回执需要核对，请重新加载表单。' };
    };
  };
}
