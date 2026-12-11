import { attachmentParentReturnFields } from '../../../../../packages/schema/src/attachmentDeleteWire';
import type { InjectionKey } from 'vue';
import type { FileUploadRequest, FileUploadResponse } from '@sc/schema';
import { inspectRecordWriteReceipt } from '../../../../../packages/schema/src/recordWriteWire';
import { ApiError } from '../../api/client';
import { readRecord } from '../../api/data';
import { uploadFile } from '../../api/files';
import type { RecordWritePolicy } from './recordWriteProtocol';
import {
  captureAttachmentMutationScope, createNativeAttachmentVersions, type NativeAttachmentVersions,
} from './nativeAttachmentVersion';

type UploadEffect = 'attachment_only' | 'parent_link' | 'versioned_parent_link';
type AttachmentUploadResult = { id: number; name: string; effect?: UploadEffect; warning?: string };

function resolveUploadEffect(value: unknown): UploadEffect | undefined {
  if (value === undefined) return undefined;
  if (value && typeof value === 'object' && !Array.isArray(value)) {
    const policy = value as Record<string, unknown>;
    if (policy.intent === 'file.upload' && policy.receipt_field === 'parent_record') {
      if (policy.effect === 'attachment_only' && policy.field === undefined && policy.version_policy === undefined) return policy.effect;
      if (policy.field === 'attachment_ids') {
        if (policy.effect === 'parent_link' && policy.version_policy === undefined) return policy.effect;
        if (policy.effect === 'versioned_parent_link' && policy.version_policy === 'recordVersionPolicy') return policy.effect;
      }
    }
  }
  throw new Error('当前表单的附件上传协议无效，请重新加载。');
}

export type UploadParentAttachment = (
  file: FileUploadRequest, ownsOperation: () => boolean,
) => Promise<AttachmentUploadResult | null>;

export const nativeFormAttachmentUpload: InjectionKey<{
  canUpload: () => boolean;
  upload: UploadParentAttachment;
}> = Symbol('native-form-attachment-upload');

export function createNativeAttachmentUpload(options: {
  declaration: () => unknown;
  recordPolicy: () => RecordWritePolicy | null;
  readContext: () => Record<string, unknown>;
  surface: () => string;
  versions?: NativeAttachmentVersions;
  read?: typeof readRecord;
  write?: typeof uploadFile;
}): UploadParentAttachment {
  const read = options.read ?? readRecord;
  const write = options.write ?? uploadFile;
  const versions = options.versions ?? createNativeAttachmentVersions();
  const invalidVersion = '无法读取当前父记录版本，请重新加载后再上传。';

  return async (file, ownsOperation) => {
    if (!ownsOperation()) return null;
    const scope = captureAttachmentMutationScope(options);
    const effect = resolveUploadEffect(scope.declaration);
    const policy = effect === 'versioned_parent_link' ? options.recordPolicy() : null;
    if (effect === 'versioned_parent_link' && !policy) throw new Error('当前表单缺少父记录版本协议。');
    const operation = versions.begin(scope, file);
    const stillOwned = () => ownsOperation() && scope.isCurrent();
    try {
      const previous = policy ? await operation.readVersion(read, policy.tokenField, stillOwned, invalidVersion) : null;
      if (!stillOwned() || !operation.current() || (policy && !previous)) return null;
      let receipt: FileUploadResponse;
      try {
        receipt = await write({ ...file, context: scope.context,
          ...(previous ? { if_match: previous, return_fields: [...attachmentParentReturnFields] } : {}),
        });
      } catch (error) {
        operation.forget();
        if (policy && previous && error instanceof ApiError && error.reasonCode === policy.conflictReasonCode && stillOwned()) {
          try {
            if (!await operation.readVersion(read, policy.tokenField, stillOwned, invalidVersion)) return null;
          } catch {
            throw new Error('父记录已更新，但暂无法重新读取。请重新加载后再上传。');
          }
          throw new Error('父记录已更新，已重新读取版本。请重新选择附件上传。');
        }
        throw error;
      }
      if (!Number.isSafeInteger(receipt?.id) || receipt.id <= 0 || receipt.model !== file.model || receipt.res_id !== file.res_id) {
        operation.forget();
        throw new Error('附件上传回执与目标记录不一致，请核对附件列表。');
      }
      const result = { id: receipt.id, name: receipt.name, effect };
      const parent = receipt.parent_record;
      if (effect === 'attachment_only' && parent?.effect === effect && parent.record_version === undefined) return result;
      operation.forget();
      if (!stillOwned()) return result;
      if (policy && previous) {
        const projection = parent?.effect === effect
          ? inspectRecordWriteReceipt({ ...parent, ids: [file.res_id] }, file.res_id, previous, attachmentParentReturnFields)
          : null;
        if (projection?.kind === 'available') operation.remember(policy.tokenField, projection.token);
        else return { ...result, warning: '附件已上传，无法核对父记录的新版本，请重新加载。' };
      } else if (effect && (parent?.effect !== effect || parent.record_version !== undefined)) {
        return { ...result, warning: '附件已上传，父记录回执与上传协议不一致。' };
      }
      return result;
    } finally {
      operation.release();
    }
  };
}
