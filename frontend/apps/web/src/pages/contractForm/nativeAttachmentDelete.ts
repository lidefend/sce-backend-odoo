import {
  attachmentParentReturnFields, readAttachmentDeletePolicy, readAttachmentDeleteReceipt, type AttachmentDeleteEffect,
} from '../../../../../packages/schema/src/attachmentDeleteWire';
import { deleteChatterAttachment } from '../../api/chatter';
import { ApiError } from '../../api/client';
import { readRecord } from '../../api/data';
import {
  captureAttachmentMutationScope, createNativeAttachmentVersions, type NativeAttachmentVersions,
} from './nativeAttachmentVersion';

type DeleteTarget = Pick<Parameters<typeof deleteChatterAttachment>[0], 'intent' | 'model' | 'res_id' | 'attachment_id'>;

export type PrepareNativeAttachmentDelete = (target: DeleteTarget) =>
  (ownsOperation: () => boolean, canDispatch?: () => boolean) => Promise<{ effect: AttachmentDeleteEffect; warning?: string } | null>;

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
    const policy = readAttachmentDeletePolicy(initial.declaration);
    const { version } = policy;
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
        let result;
        try {
          result = readAttachmentDeleteReceipt(receipt, policy, id, attachmentId, previous);
        } catch (error) {
          operation.forget();
          throw error;
        }
        if (result.effect !== 'attachment_only' || result.warning) operation.forget();
        if (!ownsWrite()) return null;
        const { token, ...effect } = result;
        if (version && token) operation.remember(version.tokenField, token);
        return effect;
      } finally {
        operation.release();
      }
    };
  };
}
